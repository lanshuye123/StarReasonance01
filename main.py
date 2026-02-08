import websockets
import asyncio
import json

from config import api_key, server_token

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

grp_msg = {
    "action": "send_group_msg",
    "params": {
        "group_id": 1022724571,
        "message": "Test!"
    }
}

pri_msg = {
    "action": "send_private_msg",
    "params": {
        "user_id": 1022724571,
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


async def progress_msg(response, websocket):
    data:dict = json.loads(response)
    print(data)
    if data.get('status',None) !=None:
        return
    if(data['post_type'] != 'message'):
        print(response)
        return None
    uid = data['sender']['user_id']
    umsg = msg_cat(data['message'])

    if umsg == '结束聊天':
        enable[uid] = False
    nickname = data['sender']['nickname']
    msg = ai.user_ask(f'[uid:{uid},nickname:{nickname}]{umsg}')

    if umsg == '智能聊天':
        enable[uid] = True

    print(f"[{uid}]{umsg}")

    if enable.get(uid, False):
        return

    match data['message_type']:
        case 'private':
            pri_msg['params']['user_id'] = uid
            pri_msg['params']['message'] = msg
            await websocket.send(json.dumps(pri_msg))
        case 'group':
            gid = data['group_id']
            grp_msg['params']['group_id'] = gid
            grp_msg['params']['message'] = msg
            await websocket.send(json.dumps(grp_msg))
    


async def client():
    uri = f'ws://{URL}:{PORT}/ws'
    headers = {
        "Authorization": f"Bearer {TOKEN}"
    }
    async with websockets.connect(uri,additional_headers=headers) as websocket:
        try:
            while True:
                response = await websocket.recv()
                await progress_msg(response, websocket)
                # print(f"服务器响应: {response}")
        except Exception as e:
            raise e

asyncio.run(client())