import typing
import json
from typing import Dict, List, Optional, Any, Callable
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

class ClientFactory:
    """对话客户端工厂 - 独立模块"""
    def __init__(self, api_key: str, base_url: str = "https://api.deepseek.com"):
        self.api_key = api_key
        self.base_url = base_url
        self.messages: List[Dict[str, Any]] = []
        self.tools: List[Tool] = []
        self.__tools_imp: Dict[str, Callable[[Dict[str, Any]], str]] = {}
        self.system_prompts: List[str] = []
    
    def __ask_imp(self) -> Dict[str, Any]:
        url = f"{self.base_url}/chat/completions"
        
        payload = {
            "model": "deepseek-chat",
            "messages": self.messages,
            "stream": False,
        }
        
        if self.tools:
            payload["tools"] = self.tools
        
        headers = {
            'Content-Type': 'application/json',
            'Accept': 'application/json',
            'Authorization': f'Bearer {self.api_key}'
        }
        
        try:
            response = requests.post(url, headers=headers, json=payload)
            response.raise_for_status()
            return response.json()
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
    
    def __imp(self) -> str:
        """内部对话实现 - 返回AI的完整回复内容"""
        # 在每次对话开始前，确保系统提示词已添加到消息中
        current_messages = []
        
        # 添加系统提示
        for prompt in self.system_prompts:
            current_messages.append({
                "role": "system",
                "content": prompt
            })
        
        # 添加历史消息（过滤掉已有的系统消息）
        for msg in self.messages:
            if msg.get("role") != "system":
                current_messages.append(msg)
        
        # 临时保存原始消息，用于后续处理
        original_messages = self.messages.copy()
        self.messages = current_messages
        
        ai_responses = []  # 收集AI的所有回复内容
        stopFlag = False
        while not stopFlag:
            response_data = self.__ask_imp()
            choice = response_data['choices'][0]
            msg = choice['message']
            
            self.messages.append(msg)
            
            # 收集AI的回复内容
            if msg.get('content'):
                ai_response = msg["content"]
                print(f'{ai_response}')
                ai_responses.append(ai_response)
            
            finish_reason = choice.get('finish_reason')
            if finish_reason != "tool_calls":
                stopFlag = True
                break
            
            tool_calls = msg.get('tool_calls')
            if not tool_calls:
                break
                
            for tool_call in tool_calls:
                tool_name = tool_call['function']['name']
                tool_args = tool_call['function']['arguments']
                
                # 打印工具调用调试信息
                print(f'[ToolCall][{tool_name}][{tool_args}]')
                
                tool_result = self.executeTool(tool_name, tool_args)
                
                # 添加工具执行结果到消息
                self.messages.append({
                    "role": "tool",
                    "tool_call_id": tool_call['id'],
                    "content": str(tool_result)
                })
        
        # 恢复原始消息结构（只保留非系统消息）
        self.messages = [msg for msg in original_messages if msg.get("role") != "system"]
        
        # 添加本次对话的用户消息和AI回复
        for msg in current_messages:
            if msg.get("role") in ["user", "assistant", "tool"]:
                # 检查是否已存在（避免重复添加）
                if msg not in self.messages:
                    self.messages.append(msg)
        
        # 返回AI的所有回复内容，用换行符连接
        return '\n'.join(ai_responses)
    
    def __call__(self) -> str:
        """调用对话并返回AI回复"""
        return self.__imp()
    
    def user_ask(self, content: str, user: str = "defaultUser") -> str:
        """用户提问，返回AI的完整回复"""
        userAskMessage = {
            "role": "user",
            "name": user,
            "content": content
        }
        
        # 添加到消息历史
        self.messages.append(userAskMessage)
        
        # 执行对话并返回AI回复
        return self.__imp()
    
    def clear_messages(self):
        """清空消息历史（保留系统提示）"""
        self.messages = []
    
    def get_conversation_history(self) -> List[Dict[str, Any]]:
        """获取完整的对话历史（包括系统提示）"""
        result = []
        # 添加系统提示
        for prompt in self.system_prompts:
            result.append({
                "role": "system",
                "content": prompt
            })
        # 添加对话历史
        result.extend(self.messages)
        return result


# 使用示例
if __name__ == "__main__":
    # 1. 创建独立的MemoryKV实例
    from Memory import MemoryKV
    memory = MemoryKV(storage_file="my_memory.json")
    
    # 2. 创建独立的ClientFactory实例
    client = ClientFactory(api_key="your-api-key-here")
    
    # 3. 将记忆模块注入到ClientFactory中
    # 这会自动注册所有记忆工具，并添加记忆系统的提示词
    memory.inject_to_client_factory(client)
    
    # 4. 可以继续添加其他系统提示（记忆系统的提示词已经添加）
    client.add_system_prompt("你是一个有用的助手，请用中文回答。")
    
    print("=== 记忆增强对话示例 ===")
    
    # 示例对话
    client.user_ask("你好，我叫李四，今年25岁")
    client.user_ask("我住在上海市浦东新区")
    client.user_ask("我喜欢吃披萨和意大利面")
    client.user_ask("提醒我明天下午3点有团队会议")
    client.user_ask("查看一下你都记住了我的哪些信息？")
    client.user_ask("我的年龄是多少？")
    client.user_ask("搜索一下所有和'会议'相关的记忆")
    
    print("\n=== 单独使用MemoryKV ===")
    # MemoryKV也可以单独使用
    print("直接写入记忆:", memory.write("test_key", "测试值"))
    print("读取记忆:", memory.read("test_key"))
    print("列出所有key:", memory.list_keys())


# 扩展示例：使用插件架构
class PluginInterface:
    """插件接口"""
    def inject_to_client_factory(self, client_factory: ClientFactory) -> None:
        pass
    
    def get_system_prompt(self) -> str:
        return ""


class CalculatorPlugin(PluginInterface):
    """计算器插件示例"""
    def inject_to_client_factory(self, client_factory: ClientFactory) -> None:
        calculator_tool: Tool = {
            "type": "function",
            "function": {
                "name": "calculate",
                "description": "执行数学计算",
                "type": "object",
                "properties": {
                    "expression": {
                        "type": "string",
                        "description": "数学表达式，如：2 + 3 * 4"
                    }
                },
                "required": ["expression"]
            }
        }
        
        def calculate_imp(args: Dict[str, Any]) -> str:
            try:
                # 安全计算（实际应用中应该使用更安全的计算方式）
                result = eval(args['expression'])
                return f"计算结果: {args['expression']} = {result}"
            except Exception as e:
                return f"[ERROR] 计算失败: {str(e)}"
        
        client_factory.registerTool(calculator_tool, calculate_imp)
        client_factory.add_system_prompt("你有计算器功能，可以进行数学计算。")


# 插件化使用示例
def example_with_plugins():
    print("\n=== 插件化示例 ===")
    
    # 创建客户端
    client = ClientFactory(api_key="your-api-key-here")
    
    # 添加基本系统提示
    client.add_system_prompt("你是一个多功能助手。")
    
    # 注入记忆插件
    from Memory import MemoryKV
    memory_plugin = MemoryKV()
    memory_plugin.inject_to_client_factory(client)
    
    # 注入计算器插件
    calculator_plugin = CalculatorPlugin()
    calculator_plugin.inject_to_client_factory(client)
    
    # 使用
    client.user_ask("计算一下 15 * 8 + 20 等于多少？")
    client.user_ask("记住我的计算结果：120")
    client.user_ask("读取一下 test_key 的记忆")