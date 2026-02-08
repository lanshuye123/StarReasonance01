from ..core import Plugin,Message

class TestPlugin(Plugin):
    def __init__(self):...

TP = TestPlugin()
@TP.on("你好")
def test_msg(msg:Message):
    print(msg)
    return msg