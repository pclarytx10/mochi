"""Hermes-style memory, kept per device: USER.md (profile) and MEMORY.md (notes).

Entries are separated by a section sign. The model edits them with the memory tool.
"""
import os
import re
import threading

from config.logger import setup_logging
from plugins_func.register import register_function, ToolType, ActionResponse, Action
from plugins_func.functions.local_common import describe

ROOT = "data/memory"
FILES = {"user": ("USER.md", 1375), "notes": ("MEMORY.md", 2200)}
SEP = "\n§\n"
LOCK = threading.Lock()


def _path(device_id, target):
    folder = re.sub(r"[^0-9a-z]+", "-", (device_id or "").lower()).strip("-")
    return os.path.join(ROOT, folder, FILES[target][0]) if folder else None


def entries(device_id, target):
    path = _path(device_id, target)
    if not path or not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        return [e.strip() for e in f.read().split("§") if e.strip()]


def _write(device_id, target, items):
    path = _path(device_id, target)
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        f.write(SEP.join(items))
    os.replace(path + ".tmp", path)


def change(device_id, action, target, content="", old_text=""):
    """Apply one edit and return a sentence describing what happened."""
    if target not in FILES or not _path(device_id, "user"):
        return "Nothing was saved: unknown target or device."
    # One line per entry; no separators, backslashes or tags that would break the prompt.
    content = " ".join(re.sub(r"[§\\<>]", " ", content or "").split())
    old = " ".join((old_text or "").split()).lower()
    with LOCK:
        items = entries(device_id, target)
        if action == "add":
            if not content:
                return "Nothing was saved: content is empty."
            if content.lower() in (e.lower() for e in items):
                return "Already saved."
            new = items + [content]
        elif action in ("replace", "remove"):
            found = [i for i, e in enumerate(items) if old and old in e.lower()]
            if len(found) != 1:
                return f"Nothing changed: old_text matches {len(found)} entries. Current entries: {items}"
            if action == "replace" and not content:
                return "Nothing changed: content is empty."
            new = items[:]
            new[found[0] : found[0] + 1] = [content] if action == "replace" else []
        else:
            return "Nothing changed: action must be add, replace or remove."
        limit = FILES[target][1]
        if len(SEP.join(new)) > limit:
            return (f"Nothing changed: the {target} file is limited to {limit} characters. "
                    f"Shorten or remove old entries first. Current entries: {items}")
        gone = [e for e in items if e not in new]
        _write(device_id, target, new)
    setup_logging().bind(tag=__name__).info(f"memory {action} ({target}) for {device_id}")
    if action == "remove":
        return f"Done: you just forgot this entry: {gone[0]}. Confirm that to the user."
    return "Done."


def prompt_block(device_id):
    """The text placed in the system prompt on every turn."""
    lines = [
        "You have long-term memory for this speaker. When the user tells you something worth knowing "
        "in a later chat (name, preferences, family, pets, routines, how they like answers) or asks you "
        "to remember or forget something, call the memory tool before replying. Use replace to correct "
        "an entry. Do not save small talk, one-off requests, passwords, financial or ID numbers, or "
        "anything that came from a web page, news or search result. Never say you saved or forgot "
        "something unless you called the tool.",
        "The entries below are facts and preferences about the user. Use them naturally, speaking to them as you.",
    ]
    for target, title in (("user", "User profile"), ("notes", "Your notes")):
        items = entries(device_id, target)
        used = len(SEP.join(items)) * 100 // FILES[target][1]
        lines.append(f"{title} ({used}% full):")
        lines += [f"- {e}" for e in items] or ["- nothing yet"]
    if not os.path.exists(_path(device_id, "user") or ""):
        lines.append(
            "There is no user profile yet. Unless you already have in this conversation, finish your next "
            "reply (but not a goodbye) by asking: would you like to set up a quick profile? If they agree, "
            "call profile_setup. If they decline, call profile_setup with declined true."
        )
    return "\n".join(lines).replace("\\", " ")


MEMORY_DESC = describe(
    "memory",
    "Save, correct or delete a lasting fact about this user. Call it whenever the user shares a lasting "
    "fact or preference, or asks you to remember or forget something. Call it once per fact.",
    {
        "action": {"type": "string", "enum": ["add", "replace", "remove"]},
        "target": {"type": "string", "enum": ["user", "notes"],
                   "description": "user: who they are and what they prefer. notes: other things to remember."},
        "content": {"type": "string", "description": "The fact, as one short English sentence. For add and replace."},
        "old_text": {"type": "string", "description": "Part of the existing entry. For replace and remove."},
    },
    ["action", "target"],
)


@register_function("memory", MEMORY_DESC, ToolType.SYSTEM_CTL)
def memory(conn, action: str, target: str, content: str = "", old_text: str = ""):
    result = change(conn.device_id, action, target, content, old_text)
    return ActionResponse(
        action=Action.REQLLM,
        result=result + " Now answer the user briefly in English. During a profile setup, ask the next question.",
    )


SETUP_DESC = describe(
    "profile_setup",
    "Start a short interview to set up or update the user's profile. Call it when the user asks to set up "
    "their profile, agrees to your offer, or asks you to get to know them. Also call it, with declined true, "
    "when they turn the offer down.",
    {"declined": {"type": "boolean", "description": "True if the user does not want a profile."}},
)


@register_function("profile_setup", SETUP_DESC, ToolType.SYSTEM_CTL)
def profile_setup(conn, declined: bool = False):
    if declined:
        # An empty profile file means "asked already": no more offers on this device.
        with LOCK:
            if not entries(conn.device_id, "user"):
                _write(conn.device_id, "user", [])
        return ActionResponse(
            action=Action.REQLLM,
            result="Noted. Tell the user briefly that they can say 'set up my profile' at any time.",
        )
    return ActionResponse(
        action=Action.REQLLM,
        result=(
            "Interview the user in English, one question per reply, and wait for each answer. Do not call the memory "
            "tool until they have answered a question, and never save that something is unknown. Ask: "
            "1) what you should call them; 2) which city they live in; 3) what they are interested in; "
            "4) whether they like short or detailed answers; 5) anything else you should remember, such as "
            "family, pets or routines. After each answer, save it with the memory tool (target user), "
            "replacing an older entry if there is one, then ask the next question. They may skip any "
            "question or stop. Skip questions the profile already answers unless they want to change them. "
            f"Current profile: {entries(conn.device_id, 'user') or 'empty'}. Now ask the first open question."
        ),
    )
