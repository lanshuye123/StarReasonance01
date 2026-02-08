import typing
import json
import os
from typing import Dict, List, Optional, Any, Callable

from AI import ClientFactory, Tool

class MemoryKV:
    """KV记忆存储类 - 独立模块"""
    def __init__(self, storage_file: str = "memory_kv.json"):
        self.storage_file = storage_file
        self.data: Dict[str, str] = {}
        self.load_from_file()
    
    def load_from_file(self):
        """从文件加载数据"""
        try:
            if os.path.exists(self.storage_file):
                with open(self.storage_file, 'r', encoding='utf-8') as f:
                    self.data = json.load(f)
        except Exception as e:
            print(f"[WARNING] Failed to load memory from {self.storage_file}: {e}")
            self.data = {}
    
    def save_to_file(self):
        """保存数据到文件"""
        try:
            with open(self.storage_file, 'w', encoding='utf-8') as f:
                json.dump(self.data, f, ensure_ascii=False, indent=2)
        except Exception as e:
            print(f"[ERROR] Failed to save memory to {self.storage_file}: {e}")
    
    def write(self, key: str, value: str) -> str:
        """写入KV对"""
        try:
            self.data[key] = value
            self.save_to_file()
            return f"成功写入记忆: key='{key}', value='{value}'"
        except Exception as e:
            return f"[ERROR] 写入失败: {str(e)}"
    
    def read(self, key: str) -> str:
        """读取指定key的值"""
        try:
            if key in self.data:
                return f"记忆内容: key='{key}', value='{self.data[key]}'"
            else:
                return f"[INFO] 未找到key='{key}'的记忆"
        except Exception as e:
            return f"[ERROR] 读取失败: {str(e)}"
    
    def list_keys(self) -> str:
        """列出所有key"""
        try:
            if not self.data:
                return "[INFO] 记忆库为空"
            
            keys = list(self.data.keys())
            result = f"记忆库中共有 {len(keys)} 个记忆:\n"
            for i, key in enumerate(keys, 1):
                value_preview = self.data[key]
                if len(value_preview) > 50:
                    value_preview = value_preview[:47] + "..."
                result += f"{i}. key='{key}' (预览: {value_preview})\n"
            return result
        except Exception as e:
            return f"[ERROR] 列出keys失败: {str(e)}"
    
    def delete(self, key: str) -> str:
        """删除指定key"""
        try:
            if key in self.data:
                del self.data[key]
                self.save_to_file()
                return f"成功删除记忆: key='{key}'"
            else:
                return f"[INFO] 未找到key='{key}'的记忆"
        except Exception as e:
            return f"[ERROR] 删除失败: {str(e)}"
    
    def search(self, keyword: str) -> str:
        """搜索包含关键词的记忆"""
        try:
            results = []
            for key, value in self.data.items():
                if keyword.lower() in key.lower() or keyword.lower() in value.lower():
                    results.append((key, value))
            
            if not results:
                return f"[INFO] 未找到包含 '{keyword}' 的记忆"
            
            result = f"找到 {len(results)} 个相关记忆:\n"
            for i, (key, value) in enumerate(results, 1):
                value_preview = value
                if len(value_preview) > 50:
                    value_preview = value_preview[:47] + "..."
                result += f"{i}. key='{key}' (预览: {value_preview})\n"
            return result
        except Exception as e:
            return f"[ERROR] 搜索失败: {str(e)}"
    
    def get_memory_system_prompt(self) -> str:
        """获取记忆系统的系统提示词"""
        return """
你是一个有记忆的LLM

## 记忆使用指南：
1. 当用户提到需要长期记住的信息时，使用 memory_write 工具保存
2. 当需要回忆之前的信息时，使用 memory_read 工具读取
3. 使用 memory_list 查看已经记住了哪些信息
4. 使用 memory_search 搜索相关记忆
5. 使用 memory_delete 删除不再需要的记忆

## 常见的记忆分类：
- 用户信息：user_name, user_age, user_birthday, user_address
- 用户偏好：user_preference_color, user_favorite_food, user_hobby
- 重要事项：important_reminder_xxx, todo_item_xxx
- 对话上下文：conversation_context_xxx

## 使用示例：
用户说："我的名字是张三" → 保存到 user_name
用户说："我喜欢蓝色" → 保存到 user_preference_color
用户说："提醒我明天开会" → 保存到 important_reminder_meeting
用户问："我的生日是什么时候？" → 读取 user_birthday
用户问："你都记住了什么？" → 使用 memory_list
"""
    
    def inject_to_client_factory(self, client_factory: 'ClientFactory') -> None:
        """将记忆模块注入到ClientFactory中"""
        
        # 1. 注册记忆写入工具
        memory_write_tool: Tool = {
            "type": "function",
            "function": {
                "name": "memory_write",
                "description": "将重要信息写入记忆库，包括用户信息、偏好、重要事项等",
                "type": "object",
                "properties": {
                    "key": {
                        "type": "string",
                        "description": "记忆的标识符，建议使用英文和下划线，如：user_name, user_preference_color, important_reminder_2024"
                    },
                    "value": {
                        "type": "string",
                        "description": "需要记住的具体内容"
                    }
                },
                "required": ["key", "value"]
            }
        }
        
        def memory_write_imp(args: Dict[str, Any]) -> str:
            return self.write(args['key'], args['value'])
        
        # 2. 注册记忆读取工具
        memory_read_tool: Tool = {
            "type": "function",
            "function": {
                "name": "memory_read",
                "description": "从记忆库中读取指定key的信息",
                "type": "object",
                "properties": {
                    "key": {
                        "type": "string",
                        "description": "要读取的记忆标识符"
                    }
                },
                "required": ["key"]
            }
        }
        
        def memory_read_imp(args: Dict[str, Any]) -> str:
            return self.read(args['key'])
        
        # 3. 注册列出所有key工具
        memory_list_tool: Tool = {
            "type": "function",
            "function": {
                "name": "memory_list",
                "description": "列出记忆库中所有的key，了解已存储了哪些信息",
                "type": "object",
                "properties": {},
                "required":[]
            }
        }
        
        def memory_list_imp(args: Dict[str, Any]) -> str:
            return self.list_keys()
        
        # 4. 注册记忆搜索工具
        memory_search_tool: Tool = {
            "type": "function",
            "function": {
                "name": "memory_search",
                "description": "在记忆库中搜索包含关键词的记忆",
                "type": "object",
                "properties": {
                    "keyword": {
                        "type": "string",
                        "description": "搜索关键词，可以是key或value中的内容"
                    }
                },
                "required": ["keyword"]
            }
        }
        
        def memory_search_imp(args: Dict[str, Any]) -> str:
            return self.search(args['keyword'])
        
        # 5. 注册记忆删除工具
        memory_delete_tool: Tool = {
            "type": "function",
            "function": {
                "name": "memory_delete",
                "description": "删除指定的记忆",
                "type": "object",
                "properties": {
                    "key": {
                        "type": "string",
                        "description": "要删除的记忆标识符"
                    }
                },
                "required": ["key"]
            }
        }
        
        def memory_delete_imp(args: Dict[str, Any]) -> str:
            return self.delete(args['key'])
        
        # 注册所有工具到ClientFactory
        client_factory.registerTool(memory_write_tool, memory_write_imp)
        client_factory.registerTool(memory_read_tool, memory_read_imp)
        client_factory.registerTool(memory_list_tool, memory_list_imp)
        client_factory.registerTool(memory_search_tool, memory_search_imp)
        client_factory.registerTool(memory_delete_tool, memory_delete_imp)
        
        # 添加记忆系统的系统提示
        client_factory.add_system_prompt(self.get_memory_system_prompt())