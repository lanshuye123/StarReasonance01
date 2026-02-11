import websockets
import asyncio
import json

import time
from config import api_key, server_token

import random

URL = 'pve.jamaccao.cn'
PORT = 18923
TOKEN = server_token

from AI import ClientFactory, Tool
from Memory import MemoryKV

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
    msg = ai.user_ask(askstr)

    for part in msg.split("\\break{}"):
        part = part.strip()

        汉字字数 = sum(1 for char in part if ord(char) > 127)


        await asyncio.sleep(sum(( random.randint(1,3) for i in range(1,汉字字数))) / 10)
        await websocket.send(reply_msg(context, part))

async def client():
    uri = f'ws://{URL}:{PORT}/ws'
    headers = {
        "Authorization": f"Bearer {TOKEN}"
    }
    async with websockets.connect(uri,additional_headers=headers) as websocket:
        try:
            while True:
                response = await websocket.recv()
                asyncio.create_task(progress_msg(response, websocket))
        except Exception as e:
            raise e

asyncio.run(client())