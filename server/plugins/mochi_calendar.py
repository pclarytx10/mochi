"""Read-only Google (iCal) calendar, merged with Mochi's reminders.

data/calendar.url holds the calendar's secret address (keep it private).
data/calendar.devices lists, one per line, the Device-Ids allowed to see it.
"""
import asyncio
import re
import time
import urllib.request
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from dateutil.rrule import rrulestr

from config.logger import setup_logging
from plugins_func.register import register_function, ToolType
from plugins_func.functions.local_common import describe
from plugins_func.functions.mochi_reminders import (
    DAYS, MONTHS, upcoming, spoken_day, parse_date, clock_words, say)

URL_FILE = "data/calendar.url"
DEVICES_FILE = "data/calendar.devices"
CACHE = {"tried": 0.0, "got": 0.0, "events": None}
PROPERTY = re.compile(r'^([A-Za-z0-9-]+)((?:;[^=;:]+=(?:"[^"]*"|[^;:]*))*):(.*)$')
PLAIN = str.maketrans({"\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"', "\u2013": "-", "\u2014": "-"})


def clean(value):
    """Event title as one short plain line the screen font can draw."""
    value = re.sub(r"\\([\\;,nN])", lambda m: " " if m[1] in "nN" else m[1], value).translate(PLAIN)
    return " ".join(re.sub(r"[^\x20-\x7e\u00a0-\u017f]|[<>\u00a7]", " ", value).split())[:60]


def stamp(params, value):
    """(naive wall time or date, its zone). Dates have no zone."""
    value = value.strip()
    if len(value) == 8:
        return datetime.strptime(value, "%Y%m%d").date(), None
    when = datetime.strptime(value[:15], "%Y%m%dT%H%M%S")
    if value.endswith("Z"):
        return when, timezone.utc
    name = re.search(r'TZID="?([^";]+)', params)
    try:
        return when, ZoneInfo(name[1]) if name else None
    except Exception:
        return when, None


def wall(value, zone, target):
    """A stamp expressed as naive wall time in the target zone (dates become midnight)."""
    if not isinstance(value, datetime):
        return datetime.combine(value, datetime.min.time())
    if zone is None:
        return value
    return value.replace(tzinfo=zone).astimezone(target).replace(tzinfo=None)  # target None: local


def parse(text):
    events, event, depth = [], None, 0
    for line in re.sub(r"\r?\n[ \t]", "", text).splitlines():
        if line == "BEGIN:VEVENT":
            event, depth = {"exdate": []}, 0
        elif event is None:
            continue
        elif line.startswith("BEGIN:"):  # alarms inside an event
            depth += 1
        elif line == "END:VEVENT":
            if "start" in event:
                events.append(event)
            event = None
        elif line.startswith("END:"):
            depth -= 1
        elif not depth and (m := PROPERTY.match(line)):
            name, params, value = m[1].upper(), m[2], m[3]
            try:
                if name in ("DTSTART", "DTEND", "RECURRENCE-ID"):
                    event[{"DTSTART": "start", "DTEND": "end", "RECURRENCE-ID": "instance"}[name]] = stamp(params, value)
                elif name == "EXDATE":
                    event["exdate"] += [stamp(params, v) for v in value.split(",")]
                elif name == "SUMMARY":
                    event["title"] = clean(value)
                elif name in ("UID", "RRULE", "STATUS"):
                    event[name.lower()] = value
            except ValueError:
                continue
    return events


def expand(events, first, last):
    """Occurrences touching first..last: (start date, end date, 'HH:MM' or '', title, end time or None)."""
    moved = {}
    for event in events:
        if "instance" in event:
            moved.setdefault(event.get("uid"), []).append(event["instance"])
    found = []
    for event in events:
        if event.get("status") == "CANCELLED":
            continue
        begin, zone = event["start"]
        all_day = not isinstance(begin, datetime)
        start = wall(begin, None, None) if all_day else begin
        if "end" in event:
            length = wall(*event["end"], zone) - start if not all_day else wall(event["end"][0], None, None) - start
        else:
            length = timedelta(days=1) if all_day else timedelta()
        starts = [start]
        if "rrule" in event and "instance" not in event:
            rule = event["rrule"]
            if m := re.search(r"UNTIL=(\d{8}(?:T\d{6}Z?)?)", rule):
                until = wall(*stamp("", m[1]), zone) if "T" in m[1] else datetime.strptime(m[1], "%Y%m%d") + timedelta(hours=23)
                rule = rule.replace(m[0], "UNTIL=" + until.strftime("%Y%m%dT%H%M%S"))
            skip = {wall(*x, zone) for x in event["exdate"] + moved.get(event.get("uid"), [])}
            low = datetime.combine(first, datetime.min.time()) - length - timedelta(days=2)
            high = datetime.combine(last, datetime.min.time()) + timedelta(days=3)
            try:
                starts = [s for s in rrulestr(rule, dtstart=start).between(low, high, inc=True) if s not in skip]
            except (ValueError, TypeError):
                starts = [start]
        for s in starts:
            if all_day:
                day, end_day, clock, finish = s.date(), (s + max(length, timedelta(days=1))).date() - timedelta(days=1), "", None
            else:
                local = wall(s, zone, None)
                finish = local + length
                day, end_day, clock = local.date(), max(local, finish - timedelta(seconds=1)).date(), local.strftime("%H:%M")
            if end_day >= first and day <= last:
                found.append((day, end_day, clock, event.get("title") or "Busy", finish))
    return found


def allowed(device_id):
    try:
        with open(DEVICES_FILE, encoding="utf-8") as handle:
            return str(device_id or "").lower() in {line.strip().lower() for line in handle if line.strip()}
    except OSError:
        return False


def _download():
    with open(URL_FILE, encoding="utf-8") as handle:
        url = handle.read().strip()
    if not url.startswith("https://"):
        raise ValueError("not https")
    with urllib.request.urlopen(url, timeout=15) as response:
        return parse(response.read(5_000_000).decode("utf-8", "replace"))


async def calendar_events():
    """Parsed events, refreshed every 15 minutes. None if the calendar has not been read."""
    now = time.monotonic()
    if now - CACHE["got"] > 900 or CACHE["events"] is None:
        if now - CACHE["tried"] > 60:
            CACHE["tried"] = now
            try:
                CACHE["events"] = await asyncio.to_thread(_download)
                CACHE["got"] = now
            except Exception as error:  # never log the address
                setup_logging().bind(tag=__name__).warning(f"calendar fetch failed: {type(error).__name__}")
    if CACHE["events"] is not None and now - CACHE["got"] > 86400:
        return None  # a day old: better to say so than to answer from it
    return CACHE["events"]


def merged(device_id, events, first, last, today):
    """[(date shown, 'HH:MM' or '', title, end, is_reminder)] in order, repeats in a week expanded."""
    rows = [(max(day, first), clock if day >= first else "", title, finish, False)
            for day, end_day, clock, title, finish in expand(events or [], first, last)]
    for day, item in upcoming(device_id, max(first, today)):
        again = day
        while again <= last:
            rows.append((again, item.get("time", ""), item["text"], None, True))
            if item.get("repeat") != "weekly":
                break
            again += timedelta(days=7)
    seen, unique = set(), []
    for row in sorted(rows, key=lambda r: (r[0], r[1])):
        key = (row[0], row[2].lower(), row[1])
        if key not in seen:
            seen.add(key)
            unique.append(row)
    return unique


def period(when, today):
    """(first, last, words) for 'today', 'friday', 'this week', 'march', 'march 5'... or None."""
    t = " ".join(str(when or "").lower().replace("?", "").split())
    t = re.sub(r"^(on|for|in) ", "", t)
    monday = today - timedelta(days=today.weekday())
    if t in ("", "soon", "upcoming", "coming up", "next few days"):
        return today, today + timedelta(days=6), "in the next week"
    if t in ("this week", "week", "the week", "rest of the week"):
        return today, monday + timedelta(days=6), "this week"
    if t == "next week":
        return monday + timedelta(days=7), monday + timedelta(days=13), "next week"
    if t in ("weekend", "this weekend", "the weekend", "next weekend"):
        saturday = monday + timedelta(days=12 if t == "next weekend" else 5)
        return max(today, saturday), saturday + timedelta(days=1), t if t.startswith(("this", "next")) else "this weekend"
    if t in ("this month", "month", "next month") or t in MONTHS:
        if t in MONTHS:
            month = MONTHS.index(t) + 1
            year = today.year + (month < today.month)
        else:
            year, month = today.year, today.month + (t == "next month")
            year, month = year + month // 13, (month - 1) % 12 + 1
        start = date(year, month, 1)
        end = (start + timedelta(days=32)).replace(day=1) - timedelta(days=1)
        return max(today, start), end, t if t not in MONTHS else "in " + t.title()
    day = today if t == "tonight" or t == DAYS[today.weekday()] else parse_date(t, today)
    if day is None:
        return None
    words = ("today", "tomorrow")[(day - today).days] if 0 <= (day - today).days <= 1 else f"on {day:%A, %B} {day.day}"
    return day, day, words


def line(row, today, with_day):
    day, clock, title = row[0], row[1], row[2]
    at = f" at {clock_words(clock)}" if clock else ""
    return f"{title}, {spoken_day(day, today)}{at}" if with_day else f"{title}{at}"


async def look(device_id, when="", search="", today=None):
    today = today or date.today()
    events = await calendar_events() if allowed(device_id) else None
    missing = " I could not read the Google calendar just now." if allowed(device_id) and events is None else ""
    words = [w for w in re.findall(r"[a-z0-9']+", str(search or "").lower())
             if w not in ("the", "my", "a", "an", "appointment", "event", "next")]
    if words:
        rows = [r for r in merged(device_id, events, today, today + timedelta(days=366), today)
                if all(w.removesuffix("'s") in r[2].lower() for w in words)]
        if not rows:
            return f"I found nothing called {' '.join(words)} in the coming year.{missing}"
        first = rows[0]
        at = f" at {clock_words(first[1])}" if first[1] else ""
        return f"{first[2]} is on {first[0]:%A, %B} {first[0].day}{at}.{missing}"
    span = period(when, today)
    if span is None:
        return "I did not catch which day you mean."
    start, end, label = span
    if end < today:
        return "That day has passed."
    rows = merged(device_id, events, max(start, today), end, today)
    if not rows:
        return f"There is nothing on your calendar {label}.{missing}"
    listed = "; ".join(line(r, today, start != end) for r in rows[:8])
    more = f"; and {len(rows) - 8} more" if len(rows) > 8 else ""
    return f"{label[0].upper()}{label[1:]}: {listed}{more}.{missing}"


async def screen_items(device_id, now=None):
    """Up to four items for today and tomorrow, for the idle screen. Only reminders carry a time, so only they chime."""
    now = now or datetime.now()
    today = now.date()
    events = await calendar_events() if allowed(device_id) else None
    items = []
    for day, clock, title, finish, is_reminder in merged(device_id, events, today, today + timedelta(days=1), today):
        if finish is not None and finish <= now:
            continue
        label = spoken_day(day, today)
        label = {"today": "today", "tomorrow": "tmrw"}.get(label, label[:3] if day - today < timedelta(days=7) else label)
        chimes = is_reminder and bool(clock)
        if clock and not chimes:
            label += " " + clock_words(clock).replace(" AM", "a").replace(" PM", "p")
        item = {"text": title, "when": label, "date": day.isoformat(), "time": clock if chimes else ""}
        if not any(i["text"] == item["text"] and not chimes for i in items):  # a weekly item shows once
            items.append(item)
        if len(items) == 4:
            break
    return items


DESC = describe(
    "calendar",
    "The user's calendar and schedule: 'what's on today', 'what's on Friday', 'what am I doing this week', "
    "'when is the dentist'. It only reads. To save something new, use reminders.",
    {
        "when": {"type": "string", "description": "As the user said it: 'today', 'tomorrow', 'friday', 'this week', 'next week', 'this weekend', 'March' or 'March 5'."},
        "search": {"type": "string", "description": "Only for 'when is ...' questions: the event's name, such as 'dentist'."},
    },
    [],
)


@register_function("calendar", DESC, ToolType.SYSTEM_CTL)
async def calendar_lookup(conn, when: str = "", search: str = ""):
    return say(await look(conn.device_id, when, search))
