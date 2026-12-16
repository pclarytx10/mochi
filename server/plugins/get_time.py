"""English replacement for the built-in Chinese lunar-calendar tool. The server always loads this name."""
from datetime import datetime

from plugins_func.register import register_function, ToolType, ActionResponse, Action
from plugins_func.functions.local_common import describe

DESC = describe("get_lunar", "Get today's date, day of the week and the current time (server local time).")


@register_function("get_lunar", DESC, ToolType.WAIT)
def get_lunar(date=None, query=None):
    now = datetime.now()
    return ActionResponse(
        Action.REQLLM, f"Answer in English. It is {now:%A, %B %d, %Y, %I:%M %p} local time.", None
    )
