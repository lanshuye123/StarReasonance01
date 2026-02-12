import typing
import json
import threading
import queue
import time
from typing import Dict, List, Optional, Any, Callable, Iterator
import requests

class Function(typing.TypedDict):
    name: str
    description: str
    type: str
    properties: typing.Dict[str, typing.Any]
    required: Optional[List[str]]

class Tool(typing.TypedDict):
    type: str
    function: Function

class StreamChunk:
    """流式数据块"""
    def __init__(self, content: str = "", tool_calls: List[Dict] = None, finish_reason: str = None):
        self.content = content
        self.tool_calls = tool_calls or []
        self.finish_reason = finish_reason

class StreamSession:
    """流式会话管理"""
    def __init__(self):
        self.chunk_queue = queue.Queue()
        self.is_active = False
        self.interrupt_flag = False
        self.error = None
        self.thread = None
    
    def start(self, target, args):
        """启动流式处理线程"""
        self.is_active = True
        self.interrupt_flag = False
        self.error = None
        self.thread = threading.Thread(target=target, args=args, daemon=True)
        self.thread.start()
    
    def stop(self):
        """停止流式处理"""
        self.interrupt_flag = True
        self.is_active = False
    
    def get_chunk(self, timeout: float = 0.1) -> Optional[StreamChunk]:
        """获取一个数据块"""
        try:
            chunk = self.chunk_queue.get(timeout=timeout)
            return chunk
        except queue.Empty:
            return None
    
    def is_finished(self) -> bool:
        """检查是否已完成"""
        return not self.is_active and self.thread and not self.thread.is_alive()
    
    def clear_queue(self):
        """清空队列"""
        while not self.chunk_queue.empty():
            try:
                self.chunk_queue.get_nowait()
            except queue.Empty:
                break
    
    def __enter__(self):
        """进入上下文管理器"""
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        """退出上下文管理器"""
        self.stop()
        self.clear_queue()

class StreamResponseIterator:
    """流式响应迭代器 - 支持with表达式"""
    def __init__(self, client, session):
        self.client = client
        self.session = session
    
    def __iter__(self):
        return self
    
    def __next__(self) -> str:
        """获取下一个内容块"""
        if not self.session or not self.session.is_active:
            raise StopIteration
        
        chunk = self.session.get_chunk(timeout=0.1)
        if chunk:
            if chunk.content:
                return chunk.content
            elif chunk.finish_reason:
                # 遇到完成原因，等待会话结束
                pass
        
        # 检查会话是否结束
        if self.session.is_finished() or not self.session.is_active:
            raise StopIteration
        
        # 没有数据块，继续等待
        return ""
    
    def __enter__(self):
        """进入上下文管理器"""
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        """退出上下文管理器"""
        if self.session:
            self.session.stop()
            self.session.clear_queue()
            self.session = None
    
    def close(self):
        """关闭迭代器"""
        if self.session:
            self.session.stop()
            self.session.clear_queue()
            self.session = None

class ClientFactory:
    """对话客户端工厂 - 支持后台异步流式和打断"""
    def __init__(self, api_key: str, base_url: str = "https://api.deepseek.com"):
        self.api_key = api_key
        self.base_url = base_url
        self.messages: List[Dict[str, Any]] = []
        self.tools: List[Tool] = []
        self.__tools_imp: Dict[str, Callable[[Dict[str, Any]], str]] = {}
        self.system_prompts: List[str] = []
        self.current_session: Optional[StreamSession] = None
        self._session_lock = threading.Lock()
    
    def __ask_imp_stream(self) -> Any:
        """内部流式请求实现"""
        url = f"{self.base_url}/chat/completions"
        
        payload = {
            "model": "deepseek-chat",
            "messages": self.messages,
            "stream": True,
        }
        
        if self.tools:
            payload["tools"] = self.tools
        
        headers = {
            'Content-Type': 'application/json',
            'Accept': 'application/json',
            'Authorization': f'Bearer {self.api_key}'
        }
        
        try:
            response = requests.post(url, headers=headers, json=payload, stream=True)
            response.raise_for_status()
            return response
        except requests.exceptions.RequestException as e:
            print(f"[ERROR] API request failed: {e}")
            if hasattr(e, 'response') and e.response is not None:
                print(f"Response content: {e.response.text}")
            raise
    
    def registerTool(self, tool: Tool, tool_imp: Callable[[Dict[str, Any]], str]):
        """注册工具"""
        self.tools.append(tool)
        self.__tools_imp[tool['function']['name']] = tool_imp
    
    def executeTool(self, tool: str, args: str) -> str:
        """执行工具"""
        try:
            args_dict = json.loads(args) if isinstance(args, str) else args
            return self.__tools_imp[tool](args_dict)
        except json.JSONDecodeError as e:
            return f'[ERROR] Invalid JSON arguments: {str(e)}'
        except KeyError as ke:
            return f'[ERROR] No such tool {tool}: {str(ke)}'
        except Exception as e:
            return f'[ERROR] Tool execution failed: {str(e)}'
    
    def add_system_prompt(self, prompt: str):
        """添加系统提示词"""
        self.system_prompts.append(prompt)
    
    def system(self, prompts: List[str]):
        """设置系统提示词（清空原有并设置新的）"""
        self.system_prompts = prompts.copy()
    
    def _stream_worker(self, session: StreamSession):
        """流式处理工作线程"""
        try:
            tool_calls = {}
            full_content = ""
            
            for line in session.response_stream.iter_lines():
                # 检查是否被打断
                if session.interrupt_flag:
                    print("\n[Interrupted] Stream stopped by user")
                    break
                
                if line:
                    line = line.decode('utf-8')
                    if line.startswith('data: '):
                        line = line[6:]
                        if line == '[DONE]':
                            break
                        
                        try:
                            chunk = json.loads(line)
                            choices = chunk.get('choices', [])
                            if not choices:
                                continue
                            
                            delta = choices[0].get('delta', {})
                            
                            # 检查是否被打断
                            if session.interrupt_flag:
                                break
                            
                            # 处理内容流
                            if 'content' in delta and delta['content'] is not None:
                                content_chunk = delta['content']
                                full_content += content_chunk
                                session.chunk_queue.put(StreamChunk(content=content_chunk))
                            
                            # 处理工具调用流
                            if 'tool_calls' in delta:
                                tool_calls_delta = delta['tool_calls']
                                for tool_delta in tool_calls_delta:
                                    index = tool_delta.get('index', 0)
                                    
                                    if index not in tool_calls:
                                        tool_calls[index] = {
                                            'id': '',
                                            'type': 'function',
                                            'function': {
                                                'name': '',
                                                'arguments': ''
                                            }
                                        }
                                    
                                    if 'id' in tool_delta:
                                        tool_calls[index]['id'] += tool_delta['id']
                                    if 'function' in tool_delta:
                                        if 'name' in tool_delta['function']:
                                            tool_calls[index]['function']['name'] += tool_delta['function']['name']
                                        if 'arguments' in tool_delta['function']:
                                            tool_calls[index]['function']['arguments'] += tool_delta['function']['arguments']
                                    
                                    # 发送工具调用数据块
                                    session.chunk_queue.put(StreamChunk(
                                        tool_calls=[{
                                            'index': index,
                                            'partial': tool_calls[index].copy()
                                        }]
                                    ))
                            
                            # 检查完成原因
                            finish_reason = choices[0].get('finish_reason')
                            if finish_reason:
                                session.chunk_queue.put(StreamChunk(finish_reason=finish_reason))
                                
                                if finish_reason == 'tool_calls' and not session.interrupt_flag:
                                    # 工具调用完成，添加完整消息
                                    tool_call_list = list(tool_calls.values())
                                    assistant_message = {
                                        "role": "assistant",
                                        "content": full_content,
                                        "tool_calls": tool_call_list
                                    }
                                    self.messages.append(assistant_message)
                                    
                                    # 执行工具调用
                                    for tool_call in tool_call_list:
                                        if session.interrupt_flag:
                                            break
                                            
                                        tool_name = tool_call['function']['name']
                                        tool_args = tool_call['function']['arguments']
                                        
                                        # 发送工具执行开始通知
                                        session.chunk_queue.put(StreamChunk(
                                            content=f"\n[ToolCall][{tool_name}][{tool_args}]\n"
                                        ))
                                        
                                        tool_result = self.executeTool(tool_name, tool_args)
                                        
                                        # 添加工具执行结果到消息
                                        self.messages.append({
                                            "role": "tool",
                                            "tool_call_id": tool_call['id'],
                                            "content": str(tool_result)
                                        })
                                        
                                        # 发送工具执行结果
                                        session.chunk_queue.put(StreamChunk(
                                            content=f"[ToolResult] {tool_result}\n"
                                        ))
                                    
                                    # 清空累积数据，准备下一轮
                                    tool_calls.clear()
                                    full_content = ""
                                    
                                    # 如果还有后续，继续请求
                                    if not session.interrupt_flag:
                                        # 重新发起请求继续对话
                                        session.chunk_queue.put(StreamChunk(finish_reason="continue"))
                                
                                elif finish_reason == 'stop':
                                    # 正常结束，添加助理消息
                                    self.messages.append({
                                        "role": "assistant",
                                        "content": full_content
                                    })
                                
                                break
                                
                        except json.JSONDecodeError as e:
                            session.chunk_queue.put(StreamChunk(
                                content=f"\n[ERROR] JSON decode error: {e}\n"
                            ))
                            continue
        
        except Exception as e:
            session.error = str(e)
            session.chunk_queue.put(StreamChunk(
                content=f"\n[ERROR] Stream processing failed: {e}\n"
            ))
        finally:
            session.is_active = False
    
    def start_streaming(self, content: str = None, user: str = "defaultUser") -> StreamSession:
        """开始后台流式对话"""
        with self._session_lock:
            # 如果已有活跃会话，先停止
            if self.current_session and self.current_session.is_active:
                self.stop_streaming()
            
            # 准备消息
            if content:
                userAskMessage = {
                    "role": "user",
                    "name": user,
                    "content": content
                }
                self.messages.append(userAskMessage)
            
            # 构建完整消息列表
            current_messages = []
            for prompt in self.system_prompts:
                current_messages.append({
                    "role": "system",
                    "content": prompt
                })
            
            for msg in self.messages:
                if msg.get("role") != "system":
                    current_messages.append(msg)
            
            # 保存原始消息
            self._original_messages = self.messages.copy()
            self.messages = current_messages
            
            # 创建新会话
            session = StreamSession()
            self.current_session = session
            
            try:
                # 发起流式请求
                response_stream = self.__ask_imp_stream()
                session.response_stream = response_stream
                
                # 启动工作线程
                session.start(self._stream_worker, (session,))
            except Exception as e:
                session.error = str(e)
                session.is_active = False
                raise
            
            return session
    
    def stop_streaming(self):
        """停止当前的流式对话"""
        with self._session_lock:
            if self.current_session:
                self.current_session.stop()
                self.current_session.clear_queue()
                
                # 恢复原始消息（如果存在）
                if hasattr(self, '_original_messages'):
                    self.messages = self._original_messages.copy()
                
                self.current_session = None
    
    def get_stream_chunk(self, timeout: float = 0.1) -> Optional[StreamChunk]:
        """获取流式数据块"""
        if self.current_session and self.current_session.is_active:
            return self.current_session.get_chunk(timeout)
        return None
    
    def is_streaming(self) -> bool:
        """检查是否正在流式对话中"""
        return self.current_session is not None and self.current_session.is_active
    
    def wait_for_stream_completion(self, timeout: float = None) -> bool:
        """等待流式对话完成"""
        if not self.current_session:
            return True
        
        start_time = time.time()
        while self.current_session.is_active:
            if timeout and (time.time() - start_time) > timeout:
                return False
            time.sleep(0.1)
        
        return True
    
    def stream_user_ask(self, content: str, user: str = "defaultUser") -> StreamResponseIterator:
        """
        用户提问，返回支持with表达式的流式迭代器
        
        使用示例:
        with client.stream_user_ask("讲个故事") as stream:
            for chunk in stream:
                if chunk:
                    print(chunk, end='', flush=True)
        
        或者:
        with client.stream_user_ask("讲个故事") as stream:
            while True:
                try:
                    chunk = next(stream)
                    if chunk:
                        print(chunk, end='', flush=True)
                except StopIteration:
                    break
        """
        session = self.start_streaming(content, user)
        return StreamResponseIterator(self, session)
    
    def __imp(self) -> str:
        """保持原有同步接口（内部使用流式但对外表现为同步）"""
        session = self.start_streaming()
        
        full_content = ""
        while self.is_streaming():
            chunk = self.get_stream_chunk(timeout=0.1)
            if chunk:
                if chunk.content:
                    print(chunk.content, end='', flush=True)
                    full_content += chunk.content
                if chunk.finish_reason:
                    if chunk.finish_reason == 'continue':
                        # 继续处理后续对话
                        pass
        
        return full_content
    
    def __call__(self) -> str:
        """调用对话并返回AI回复（同步接口）"""
        return self.__imp()
    
    def user_ask(self, content: str, user: str = "defaultUser") -> str:
        """用户提问，返回AI的完整回复（同步接口）"""
        session = self.start_streaming(content, user)
        full_content = ""
        while self.is_streaming():
            chunk = self.get_stream_chunk(timeout=0.1)
            if chunk and chunk.content:
                full_content += chunk.content
        return full_content
    
    def clear_messages(self):
        """清空消息历史（保留系统提示）"""
        self.messages = []
    
    def get_conversation_history(self) -> List[Dict[str, Any]]:
        """获取完整的对话历史（包括系统提示）"""
        result = []
        for prompt in self.system_prompts:
            result.append({
                "role": "system",
                "content": prompt
            })
        result.extend(self.messages)
        return result

# 扩展示例：使用插件架构
class PluginInterface:
    """插件接口"""
    def inject_to_client_factory(self, client_factory: ClientFactory) -> None:
        pass
    
    def get_system_prompt(self) -> str:
        return ""

# 使用示例
if __name__ == "__main__":
    from config import api_key
    client = ClientFactory(api_key)
    
    # 新的stream_user_ask接口 - 支持with表达式
    def stream_user_ask_example():
        """使用with表达式逐块读取AI回复"""
        print("=== Stream with with expression ===")
        
        with client.stream_user_ask("讲个简短的笑话") as stream:
            for chunk in stream:
                if chunk:
                    print(chunk, end='', flush=True)
        
        print("\n" + "="*50)
    
    # 手动迭代示例
    def manual_iteration_example():
        """手动使用next()迭代"""
        print("=== Manual iteration ===")
        
        with client.stream_user_ask("你好，请自我介绍") as stream:
            iterator = iter(stream)
            while True:
                try:
                    chunk = next(iterator)
                    if chunk:
                        print(chunk, end='', flush=True)
                except StopIteration:
                    break
        
        print("\n" + "="*50)
    
    # 多轮对话示例
    def multi_turn_example():
        """多轮对话示例"""
        print("=== Multi-turn conversation ===")
        
        # 第一轮
        with client.stream_user_ask("天空是什么颜色？") as stream:
            for chunk in stream:
                if chunk:
                    print(chunk, end='', flush=True)
        
        print("\n---")
        
        # 第二轮
        with client.stream_user_ask("为什么会是蓝色？") as stream:
            for chunk in stream:
                if chunk:
                    print(chunk, end='', flush=True)
        
        print("\n" + "="*50)
    
    # 打断示例
    def interrupt_example():
        """在with表达式中打断示例"""
        print("=== Interrupt in with expression ===")
        
        stream_iter = client.stream_user_ask("讲一个很长的故事")
        with stream_iter as stream:
            chunk_count = 0
            for chunk in stream:
                if chunk:
                    print(chunk, end='', flush=True)
                    chunk_count += 1
                    # 收到10个块后打断
                    if chunk_count >= 10:
                        print("\n[用户打断]")
                        stream.close()  # 或者使用break，with会自动清理
                        break
        
        print("\n" + "="*50)
    
    # 原有同步接口保持不变
    def sync_example():
        """原有同步接口示例"""
        print("=== Original sync API ===")
        response = client.user_ask("写一句诗")
        print(f"完整回复: {response}")
        print("="*50)
    
    # 运行示例
    stream_user_ask_example()
    manual_iteration_example()
    multi_turn_example()
    interrupt_example()
    sync_example()