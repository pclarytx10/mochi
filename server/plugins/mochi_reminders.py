"""Dated reminders, kept per device in data/memory/<device>/reminders.json.

The model passes the date the way the user said it; it is worked out here, so the model
does not need to know today's date.
"""
import json
import os
import re
import threading
from datetime import date, datetime, timedelta

from plugins_func.register import register_function, ToolType, ActionResponse, Action
from plugins_func.functions.local_common import describe

ROOT = "data/memory"
LOCK = threading.Lock()
DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august",
          "september", "october", "november", "december"]
LIMIT = 30


def _path(device_id):
    folder = re.sub(r"[^0-9a-z]+", "-", str(device_id or "").lower()).strip("-")
    return os.path.join(ROOT, folder, "reminders.json") if folder else None


def parse_date(text, today):
    """'today', 'tomorrow', a weekday, 'in 3 days', 'March 5', '03-05' or '2027-03-05'. None if unclear."""
    t = re.sub(r"(\d)(st|nd|rd|th)\b", r"\1", " ".join(str(text or "").lower().replace(",", " ").split()))
    t = re.sub(r"^(on|this|next) ", "", t)
    try:
        if t == "today":
            return today
        if t == "tomorrow":
            return today + timedelta(days=1)
        if t in DAYS:  # the next one, never today
            return today + timedelta(days=(DAYS.index(t) - today.weekday() - 1) % 7 + 1)
        if m := re.fullmatch(r"in (\d{1,3}) (day|week)s?", t):
            return today + timedelta(days=int(m[1]) * (7 if m[2] == "week" else 1))
        if m := re.fullmatch(r"(\d{4})-(\d\d?)-(\d\d?)", t):
            return date(int(m[1]), int(m[2]), int(m[3]))
        month = day = year = None
        if m := re.fullmatch(r"(\d\d?)[-/](\d\d?)", t):
            month, day = int(m[1]), int(m[2])
        elif m := re.fullmatch(r"([a-z]{3,}) (\d\d?)(?: (\d{4}))?", t):
            month = next((i + 1 for i, n in enumerate(MONTHS) if n.startswith(m[1])), None)
            day, year = int(m[2]), m[3]
        if month is None:
            return None
        if year:
            return date(int(year), month, day)
        found = date(today.year, month, day)
        return found if found >= today else date(today.year + 1, month, day)
    except ValueError:
        return None


def parse_days(text, today, repeat):
    """One or more dates and the repeat: 'every monday and thursday' gives two weekly ones.
    Returns ([], repeat) if any part is unclear."""
    t = " ".join(str(text or "").lower().split())
    if re.match(r"(every|each|weekly) ", t):
        t = t.split(" ", 1)[1]
        repeat = "weekly"
    plural = [name + "s" for name in DAYS]
    parts = [p for p in re.split(r"\s*(?:,|&|\band\b)\s*", t) if p]
    parts = [re.sub(r"^(every|each) ", "", p) for p in parts]
    if parts and all(p in plural for p in parts):
        repeat = "weekly"
    parts = [p[:-1] if p in plural else p for p in parts]
    # "Every Monday" said on a Monday includes today.
    found = [today if repeat == "weekly" and p == DAYS[today.weekday()] else parse_date(p, today) for p in parts]
    if not found and t:
        found = [None]
    return ([] if None in found else found), repeat


def parse_time(text):
    """'HH:MM', '5pm' or '5:30 p.m.' as HH:MM; '' if not given; None if unclear."""
    t = str(text or "").lower().replace(".", "").replace(" ", "")
    if not t:
        return ""
    m = re.fullmatch(r"(\d\d?)(?::(\d\d))?(am|pm)?", t)
    if not m:
        return None
    hour, minute = int(m[1]), int(m[2] or 0)
    if m[3]:
        if not 1 <= hour <= 12:
            return None
        hour = hour % 12 + (12 if m[3] == "pm" else 0)
    return f"{hour:02d}:{minute:02d}" if hour < 24 and minute < 60 else None


def occurrence(item, today):
    """The next date this reminder falls on, or None once a one-off has passed."""
    first = date.fromisoformat(item["date"])
    if first >= today:
        return first
    if item.get("repeat") == "weekly":
        return today + timedelta(days=(first.weekday() - today.weekday()) % 7)
    if item.get("repeat") == "yearly":
        for year in (today.year, today.year + 1):
            day = min(first.day, 28) if first.month == 2 else first.day
            if (again := date(year, first.month, day)) >= today:
                return again
    return None


def spoken_day(day, today):
    delta = (day - today).days
    if delta in (0, 1):
        return ("today", "tomorrow")[delta]
    return day.strftime("%A") if delta < 7 else f"{day:%b} {day.day}"


def clock_words(clock):
    """'15:00' as '3 PM', '' stays ''."""
    if not clock:
        return ""
    hour, minute = int(clock[:2]), int(clock[3:5])
    return f"{(hour + 11) % 12 + 1}" + (f":{minute:02d}" if minute else "") + (" PM" if hour >= 12 else " AM")


def say(text):
    """Speak the tool's own words, so the model cannot claim something that did not happen."""
    return ActionResponse(Action.RESPONSE, None, text)


def _load(path):
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return []


def upcoming(device_id, today=None):
    """[(date, item)] still to come, soonest first."""
    today = today or date.today()
    path = _path(device_id)
    found = [(occurrence(i, today), i) for i in (_load(path) if path else [])]
    return sorted([(d, i) for d, i in found if d], key=lambda p: (p[0], p[1].get("time", "")))


def change(device_id, action, text="", when="", at="", repeat="none", now=None):
    today = (now or datetime.now()).date()
    path = _path(device_id)
    if not path:
        return "I could not save that on this device."
    text = " ".join(re.sub(r"[§\\<>]", " ", str(text or "")).split())[:60]
    with LOCK:
        kept = [i for _, i in upcoming(device_id, today)]
        if action == "add":
            days, repeat = parse_days(when, today, repeat)
            clock = parse_time(at)
            if not text or not days or clock is None or min(days) < today:
                return "I did not save that. Tell me what it is, and a day that is today or later."
            if len(kept) + len(days) > LIMIT:
                return "I did not save that. There are already 30 reminders, so remove one first."
            repeat = repeat if repeat in ("weekly", "yearly") else "none"
            for day in days:
                entry = {"text": text, "date": day.isoformat(), "time": clock, "repeat": repeat}
                if entry not in kept:
                    kept.append(entry)
            named = " and ".join(f"{d:%A, %B} {d.day}" for d in days)
            result = (f"Saved: {text} on {named}" + (f" at {clock_words(clock)}" if clock else "")
                      + (f", every {'week' if repeat == 'weekly' else 'year'}" if repeat != "none" else "") + ".")
        elif action == "remove":
            found = [i for i in kept if text and text.lower() in i["text"].lower()]
            if len({i["text"].lower() for i in found}) != 1:
                names = ", ".join(dict.fromkeys(i["text"] for i in (found or kept)))
                if not names:
                    return "I removed nothing. There are no reminders."
                return f"I removed nothing yet. Which one do you mean: {names}?"
            kept = [i for i in kept if i not in found]
            result = f"Removed the reminder: {found[0]['text']}."
        elif action == "list":
            rows = [f"{i['text']}: {spoken_day(d, today)}" + (f" at {clock_words(i['time'])}" if i.get("time") else "")
                    for d, i in upcoming(device_id, today)]
            return "Your reminders: " + "; ".join(rows) + "." if rows else "You have no reminders."
        else:
            return "I did not change anything. I can add, list or remove reminders."
        os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
        with open(path + ".tmp", "w", encoding="utf-8") as handle:
            json.dump(kept, handle)
        os.replace(path + ".tmp", path)
    return result


_DAY = "(?:" + "|".join(DAYS) + ")s?"
_WHEN = rf"(?:(?:every|each) )?{_DAY}(?:(?: ?,? and | ?& ?| ?, ?)(?:(?:every|each) )?{_DAY})*"
_CHORE = r"(?P<chore>(?:trash|garbage|rubbish|recycling|compost|yard waste|bulk trash)(?: and recycling)?)"
CHORES = [re.compile(rf"(?P<days>{_WHEN}) (?:is|are) (?:our |my )?{_CHORE} (?:days?|pick ?up)"),
          re.compile(rf"{_CHORE} (?:day|pick ?up) is (?:on )?(?P<days>{_WHEN})")]


def chore(device_id, text, now=None):
    """'Tuesday is recycling day' is saved here, without the model, which sometimes only says it did.
    Returns what to say, or None for anything else."""
    t = " ".join(str(text or "").lower().split())
    if t.endswith("?"):
        return None
    t = re.sub(r"^(hey )?mochi[,.!]? ", "", t).strip(" .!")
    for pattern in CHORES:
        if m := pattern.fullmatch(t):
            name = m["chore"].capitalize() + " day"
            return change(device_id, "add", name, m["days"], "", "weekly", now)
    return None


DESC = describe(
    "reminders",
    "Reminders for a day or date (for list or remove, text and date may be empty), such as 'remind me Friday to call the bank', 'trash day is every Tuesday', "
    "'Mom's birthday is March 5' or 'what are my reminders'. Call it straight away to save: nothing is saved unless "
    "you call it. A time is optional, so do not ask for one. Not for delays like 'in 10 minutes': use the timer.",
    {
        "action": {"type": "string", "enum": ["add", "list", "remove"]},
        "text": {"type": "string", "description": "What to remember, a few words. For remove, part of it."},
        "date": {"type": "string", "description": "As the user said it: 'today', 'tomorrow', 'friday', 'monday and thursday', 'in 3 days', 'March 5' or '2027-03-05'."},
        "time": {"type": "string", "description": "Optional clock time such as '17:30' or '5pm'."},
        "repeat": {"type": "string", "enum": ["none", "weekly", "yearly"]},
    },
    ["action", "text", "date"],
)


@register_function("reminders", DESC, ToolType.SYSTEM_CTL)
async def reminders(conn, action: str = "", text: str = "", date: str = "", time: str = "", repeat: str = "none"):
    # The model sometimes leaves arguments out; say what is missing so that it calls again.
    if not action:
        if not (text and date):
            return ActionResponse(Action.REQLLM, "Nothing was saved yet. Call reminders again now with action, "
                                  "text and date filled in, for example action 'add', text 'Trash day', "
                                  "date 'monday and thursday', repeat 'weekly'. Say nothing first.", None)
        action = "add"
    return say(change(conn.device_id, action, text, date, time, repeat))
