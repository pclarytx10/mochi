"""English replacement for the built-in goodbye tool, whose Chinese wording drew Chinese farewells."""
import re

from config.logger import setup_logging
from plugins_func.register import register_function, ToolType, ActionResponse, Action
from plugins_func.functions.local_common import describe

DESC = describe(
    "handle_exit_intent",
    "Call this when the user wants to end the conversation, for example by saying goodbye.",
    {"say_goodbye": {"type": "string", "description": "A short, friendly farewell in English."}},
    ["say_goodbye"],
)


@register_function("handle_exit_intent", DESC, ToolType.SYSTEM_CTL)
def handle_exit_intent(conn, say_goodbye: str | None = None):
    # The voice is English only, so never pass on a farewell in another script.
    if not say_goodbye or re.search(r"[　-鿿가-힯＀-￯]", say_goodbye):
        say_goodbye = "Goodbye!"
    conn.close_after_chat = True
    setup_logging().bind(tag=__name__).info(f"conversation ended: {say_goodbye}")
    return ActionResponse(action=Action.RESPONSE, result="ended", response=say_goodbye)
