import asyncio
MSGLOOP = asyncio.new_event_loop()
LP2 = asyncio.new_event_loop()


async def a():
    print('aaa')

asyncio.run_coroutine_threadsafe(a(), LP2)