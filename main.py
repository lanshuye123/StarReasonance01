import websockets
import asyncio
import json

import time
from config import api_key, server_token

import random
import threading

URL = 'pve.jamaccao.cn'
PORT = 18923
TOKEN = server_token

class LoopManager:
    def __init__(self):
        self.loop = None
        self.thread = None
    
    def start(self):
        """在新线程中启动事件循环"""
        self.thread = threading.Thread(target=self._run_loop, daemon=True)
        self.thread.start()
    
    def _run_loop(self):
        self.loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self.loop)
        self.loop.run_forever()
    
    def run_coroutine(self, coro):
        """线程安全地运行协程"""
        if self.loop and self.loop.is_running():
            return asyncio.run_coroutine_threadsafe(coro, self.loop)
        return None

# 初始化事件循环管理器
MsgLoopManager = LoopManager()
MsgLoopManager.start()

from AI import ClientFactory, Tool
from Memory import MemoryKV

class StatusMachine(enumerate):
    IDLE = 0
    Replying = 1

MainStatusMachine = StatusMachine.IDLE

memory = MemoryKV(storage_file="my_memory.json")
ai = ClientFactory(api_key)
memory.inject_to_client_factory(ai)
with open("prompt.md") as prompt:
    prompt = prompt.read()
    ai.system([prompt])

group_message_tempate = {
    "action": "send_group_msg",
    "params": {
        "group_id": 0,
        "message": "Test!"
    }
}

private_message_tempate = {
    "action": "send_private_msg",
    "params": {
        "user_id": 0,
        "message": "Test!"
    }
}

enable = {}

def msg_cat(array)->str:
    # [{"type":"text","data":{"text":"test"}}]
    s = ""
    for i in array:
        if i['type'] == 'text':
            s = s + i["data"]["text"]
    return s

def reply_msg(context, msg) -> str:
    match context['message_type']:
        case 'private':
            private_message_tempate['params']['user_id'] = context['sender']['user_id']
            private_message_tempate['params']['message'] = msg
            return json.dumps(private_message_tempate)
        case 'group':
            gid = context['group_id']
            group_message_tempate['params']['group_id'] = gid
            group_message_tempate['params']['message'] = msg
            return json.dumps(group_message_tempate)
        case _:
            return json.dumps({})

async def progress_msg(response, websocket):
    context:dict = json.loads(response)
    print(context)
    if context.get('status',None) !=None:
        return
    if(context['post_type'] != 'message'):
        print(response)
        return None
    uid = context['sender']['user_id']
    umsg = msg_cat(context['message'])

    if umsg == '智能聊天':
        enable[uid] = True
        reply_msg(context, '已开启智能聊天。')
        return

    if umsg == '结束聊天':
        enable[uid] = False
        reply_msg(context, '已结束智能聊天。')
        return

    if enable.get(uid, False):
        return

    nickname = context['sender']['nickname']
    timestr = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime()) 
    askstr = f'[uid:{uid},nickname:{nickname}][{timestr}]{umsg}'
    print(askstr)

    break_str = "\\break{}"

    with ai.stream_user_ask(askstr) as reply:
        reply_str = ""
        for chunk in reply:
            reply_str += chunk
            if reply_str.find(break_str) != -1:
                (part, reply_str) = reply_str.split(break_str, 1)
                MsgLoopManager.run_coroutine(websocket.send(reply_msg(context, part)))

    # for part in msg.split("\\break{}"):
    #     part = part.strip()
    #     汉字字数 = sum(1 for char in part if ord(char) > 127)
    #     await asyncio.sleep(sum(( random.randint(1,3) for i in range(1,汉字字数))) / 10)

async def client():
    uri = f'ws://{URL}:{PORT}/ws'
    headers = {
        "Authorization": f"Bearer {TOKEN}"
    }
    async with websockets.connect(uri,additional_headers=headers) as websocket:
        try:
            while True:
                response = await websocket.recv()
                MsgLoopManager.run_coroutine(progress_msg(response, websocket))
        except Exception as e:
            raise e

asyncio.run(client())