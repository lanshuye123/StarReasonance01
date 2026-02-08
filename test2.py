from AI import ClientFactory, Tool
from Memory import MemoryKV
from typing import Dict, Any

from config import api_key

if __name__ == "__main__":
    memory = MemoryKV(storage_file="my_memory.json")
    client = ClientFactory(api_key)
    memory.inject_to_client_factory(client)
    with open("prompt.md") as prompt:
        prompt = prompt.read()
        client.system([prompt])
    print("=== 记忆增强对话示例 ===")
    # 示例对话
    a = client.user_ask("[uid:927980270,nickname:岚椿铧]我们作业到还可以，就是数学物理方法有点难。")
    print('-----')
    print(a)
    print('-----')
    print(client.messages)