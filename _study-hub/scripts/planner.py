"""Study Hub: recommended writing times from the Google Calendar.

Claude reads the calendar with the Google Calendar connector (list_events, next 7 days) and passes the
JSON results to `hub.py calendar --events <file> ...`. This module keeps only what planning needs:
busy times, the user's own "Study: <subject>" blocks (subject only, no titles) and public holidays.
The hub's own "Study Hub: ..." events (created only with his OK) keep their time, id and title, so the
plan can fill them and tell when one no longer fits. It writes _study-hub/calendar.json. The plan itself
is recomputed on every dashboard build, so it follows the handwriting queue: free gaps between events,
inside the study window from the settings.
"""
import datetime
import json
import math
import os
import re

try:
    from zoneinfo import ZoneInfo
except ImportError:  # Python < 3.9
    ZoneInfo = None

CAL_DEFAULTS = {
    "enabled": True,
    "calendars": ["primary"],
    "day_start": "07:00",
    "day_end": "21:30",
    "buffer_minutes": 10,
    "timezone": "Europe/Berlin",
}

STUDY_RE = re.compile(r"^\s*(study|lernen|revise|revision|review|wiederholen|üben)\b", re.I)
HUB_RE = re.compile(r"^\s*study\s*hub\s*:", re.I)  # writing sessions the hub put into the calendar (with his OK)
BUILTIN_KEYWORDS = {
    "ibm": ["ibm", "international business management", "business management"],
    "mathematics": ["math", "maths", "mathematics", "mathe", "mathematik"],
    "chemistry": ["chem", "chemistry", "chemie"],
    "material-science": ["materials science", "material science", "matsci", "werkstoff"],
    "techdraw-cad": ["td", "technical drawing", "tecdraw", "techdraw", "cad"],
    "project-management": ["project management", "pm", "projektmanagement"],
    "time-management": ["time management", "tm", "zeitmanagement"],
    "business-english": ["business english", "english", "englisch"],
}


def settings(cfg):
    out = dict(CAL_DEFAULTS)
    out.update(cfg.get("calendar") or {})
    return out


def hm(s):
    h, m = s.split(":")
    return int(h) * 60 + int(m)


def fmt(mins):
    return "%02d:%02d" % (mins // 60, mins % 60)


def subject_of(title, cfg):
    """Subject slug of a 'Study: ...' block, or None."""
    if not STUDY_RE.match(title or ""):
        return None
    low = (title or "").lower()
    best = None
    for s in cfg["subjects"]:
        words = set(BUILTIN_KEYWORDS.get(s["slug"], []))
        words.update(w.lower() for w in s.get("calendar_keywords", []))
        words.update([s["name"].lower(), (s.get("short") or "").lower()])
        for w in words:
            if w and re.search(r"(?<![a-z])" + re.escape(w) + r"(?![a-z])", low):
                if best is None or len(w) > best[1]:
                    best = (s["slug"], len(w))
    return best[0] if best else "any"


def import_events(cfg, payloads, now=None):
    """payloads: list of list_events results (dicts). Returns the calendar.json content."""
    st = settings(cfg)
    tz = ZoneInfo(st["timezone"]) if ZoneInfo else None
    days = {}
    lo = hi = None

    def day(d):
        return days.setdefault(d, {"busy": [], "study": [], "allday": [], "hub": []})

    for p in payloads:
        if isinstance(p, list):
            p = {"events": p}
        cal_name = (p.get("summary") or "").lower()
        holiday_cal = "holiday" in cal_name or "feiertag" in cal_name
        for e in p.get("events", []):
            if e.get("status") == "cancelled":
                continue
            s, en = e.get("start") or {}, e.get("end") or {}
            if "date" in s and "dateTime" not in s:
                d0 = datetime.date.fromisoformat(s["date"])
                d1 = datetime.date.fromisoformat(en.get("date", s["date"]))
                while d0 < max(d1, d0 + datetime.timedelta(days=1)):
                    label = (e.get("summary") or "")[:60] if holiday_cal else "all-day event"
                    if label not in day(d0.isoformat())["allday"]:
                        day(d0.isoformat())["allday"].append(label)
                    d0 += datetime.timedelta(days=1)
                continue
            try:
                a = datetime.datetime.fromisoformat(s["dateTime"].replace("Z", "+00:00"))
                b = datetime.datetime.fromisoformat(en["dateTime"].replace("Z", "+00:00"))
            except (KeyError, ValueError):
                continue
            if tz:
                a, b = a.astimezone(tz), b.astimezone(tz)
            if HUB_RE.match(e.get("summary") or ""):
                # the hub's own session: its title was written by the hub, so it may be kept to check it against the plan
                if a.date() == b.date():
                    day(a.date().isoformat())["hub"].append({"start": fmt(a.hour * 60 + a.minute), "end": fmt(b.hour * 60 + b.minute),
                                                             "id": e.get("id") or "", "title": (e.get("summary") or "").strip()[:200]})
                continue
            subj = subject_of(e.get("summary"), cfg)
            cur = a
            while cur < b:
                d = cur.date()
                end_of_day = datetime.datetime.combine(d + datetime.timedelta(days=1), datetime.time(0), tzinfo=cur.tzinfo)
                seg_end = min(b, end_of_day)
                start_m = cur.hour * 60 + cur.minute
                end_m = 1440 if seg_end == end_of_day else seg_end.hour * 60 + seg_end.minute
                if end_m > start_m:
                    day(d.isoformat())["busy"].append([fmt(start_m), fmt(min(end_m, 1439))])
                    if subj:
                        day(d.isoformat())["study"].append({"start": fmt(start_m), "end": fmt(min(end_m, 1439)), "subject": subj})
                lo = d if lo is None or d < lo else lo
                hi = d if hi is None or d > hi else hi
                cur = seg_end
    for d in days.values():
        d["busy"] = merge([(hm(a), hm(b)) for a, b in d["busy"]], fmt_out=True)
        d["study"].sort(key=lambda x: x["start"])
        d["hub"].sort(key=lambda x: x["start"])
    now = now or datetime.datetime.now()
    start = now.date()
    end = start + datetime.timedelta(days=6)
    if hi and hi > end:
        end = hi
    for k in range((end - start).days + 1):
        day((start + datetime.timedelta(days=k)).isoformat())
    return {"checked": now.strftime("%Y-%m-%dT%H:%M"), "from": start.isoformat(), "to": end.isoformat(),
            "timezone": st["timezone"], "days": dict(sorted(days.items()))}


def merge(intervals, fmt_out=False):
    out = []
    for a, b in sorted(intervals):
        if out and a <= out[-1][1]:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return [[fmt(a), fmt(b)] for a, b in out] if fmt_out else out


def free_gaps(cal_day, st, earliest=None):
    lo, hi = hm(st["day_start"]), hm(st["day_end"])
    if earliest is not None:
        lo = max(lo, earliest)
    buf = int(st["buffer_minutes"])
    busy = merge([(max(0, hm(a) - buf), min(1440, hm(b) + buf)) for a, b in cal_day.get("busy", [])])
    gaps, cur = [], lo
    for a, b in busy:
        if b <= cur:
            continue
        if a > cur:
            gaps.append([cur, min(a, hi)])
        cur = max(cur, b)
        if cur >= hi:
            break
    if cur < hi:
        gaps.append([cur, hi])
    return [g for g in gaps if g[1] - g[0] >= 5]


def make_plan(cfg, cal, mixed, reviews, today, now=None, days=7, used_today=0):
    """mixed: [(mid, m)] in handwriting order; reviews: [(mid, m, why)]; used_today: minutes already marked done today.
    Returns [{"date", "sessions": [{"start", "end", "where", "items": [{"id", "kind", "min"}]}], "unplaced": [...],
              "allday": [...], "known": bool, "events": [{"start", "end", "id", "title", "items"}]}].
    "events" are the hub's own calendar events that have not started yet, with what the plan puts into them."""
    st = settings(cfg)
    per = int(cfg.get("minutes_per_summary", 25))
    rev = int(cfg.get("minutes_per_review", 10))
    daily = int(cfg.get("daily_minutes", 60))
    queue = list(mixed)
    reviews = list(reviews)
    now = now or datetime.datetime.now()
    out = []
    carry = []
    for k in range(days):
        d = today + datetime.timedelta(days=k)
        iso = d.isoformat()
        cal_day = (cal or {}).get("days", {}).get(iso)
        known = cal_day is not None
        # the tasks of the day: carried over first, then the rotation, inside the daily minutes
        # (today minus what he has already marked done today, so finishing early does not shift the whole week)
        tasks, left = [], daily - (used_today if k == 0 else 0)
        fresh = left == daily
        for t in carry:
            tasks.append(t)
            left -= t["min"]
        carry = []
        while queue and (left >= per * queue[0][1].get("sheets", 1) or (fresh and not tasks)):
            mid, m = queue.pop(0)
            cost = per * m.get("sheets", 1)
            tasks.append({"id": mid, "kind": "write", "min": cost, "subject": m["subject"]})
            left -= cost
        while reviews and left >= rev:
            mid, m, why = reviews.pop(0)
            tasks.append({"id": mid, "kind": "review", "min": rev, "subject": m["subject"], "why": why})
            left -= rev
        entry = {"date": iso, "sessions": [], "unplaced": [], "allday": (cal_day or {}).get("allday", []), "known": known, "events": []}
        if not known:
            entry["unplaced"] = tasks
            out.append(entry)
            continue
        earliest = None
        if d == now.date():
            earliest = int(math.ceil((now.hour * 60 + now.minute + 10) / 5.0) * 5)
        # first the writing sessions already in his calendar ("Study Hub: ..."), in the order of the day
        placed = []
        busy_iv = [(hm(a), hm(b)) for a, b in cal_day.get("busy", [])]
        for hs in cal_day.get("hub", []):
            s0, s1 = hm(hs["start"]), hm(hs["end"])
            if earliest is not None and s1 <= earliest:
                continue  # already over
            clash = any(a < s1 and b > s0 for a, b in busy_iv)  # another event was put on top of it: not usable
            cur = max(s0, earliest or 0)
            items = []
            for t in ([] if clash else tasks):
                if t not in placed and cur + t["min"] <= s1:
                    items.append(t)
                    placed.append(t)
                    cur += t["min"]
            if items:
                entry["sessions"].append({"start": fmt(max(s0, earliest or 0)), "end": fmt(cur), "where": "calendar", "items": items,
                                          "event": [hs["start"], hs["end"]], "event_id": hs.get("id", "")})
            if earliest is None or s0 >= earliest:  # not started yet: its title can be checked against the plan
                entry["events"].append({"start": hs["start"], "end": hs["end"], "id": hs.get("id", ""), "title": hs.get("title"),
                                        "items": items, "clash": clash})
        todo = [t for t in tasks if t not in placed]
        # what does not fit into those sessions goes into free gaps, never on top of a session
        taken = dict(cal_day, busy=cal_day.get("busy", []) + [[hs["start"], hs["end"]] for hs in cal_day.get("hub", [])])
        gaps = free_gaps(taken, st, earliest)
        need = sum(t["min"] for t in todo)
        fit = next((g for g in gaps if g[1] - g[0] >= need), None)
        if todo and fit:
            entry["sessions"].append({"start": fmt(fit[0]), "end": fmt(fit[0] + need), "where": "free", "items": todo})
            placed += todo
        else:
            for t in todo:
                g = next((g for g in gaps if g[1] - g[0] >= t["min"]), None)
                if g:
                    last = entry["sessions"][-1] if entry["sessions"] else None
                    if last and last["where"] == "free" and hm(last["end"]) == g[0]:
                        last["items"].append(t)
                        last["end"] = fmt(g[0] + t["min"])
                    else:
                        entry["sessions"].append({"start": fmt(g[0]), "end": fmt(g[0] + t["min"]), "where": "free", "items": [t]})
                    g[0] += t["min"]
                    placed.append(t)
        rest = [t for t in tasks if t not in placed]
        # no free gap left: use one of the user's own study blocks, same subject first
        blocks = [dict(b) for b in cal_day.get("study", []) if earliest is None or hm(b["end"]) - max(hm(b["start"]), earliest) >= per]
        for t in list(rest):
            cand = [b for b in blocks if b["subject"] == t["subject"]] or [b for b in blocks if b["subject"] == "any"]
            cand = [b for b in cand if hm(b["end"]) - max(hm(b["start"]), earliest or 0) >= t["min"]]
            if cand:
                b = cand[0]
                s0 = max(hm(b["start"]), earliest or 0)
                entry["sessions"].append({"start": fmt(s0), "end": fmt(s0 + t["min"]), "where": "study", "items": [t],
                                          "block": [b["start"], b["end"]]})
                b["start"] = fmt(s0 + t["min"])
                rest.remove(t)
        entry["sessions"].sort(key=lambda s: s["start"])
        # writing that found no time moves to the next day; reviews are dropped for today
        carry = [t for t in rest if t["kind"] == "write"]
        entry["unplaced"] = rest
        out.append(entry)
    return out


def load(hub):
    try:
        with open(os.path.join(hub, "calendar.json"), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def save(hub, cal):
    path = os.path.join(hub, "calendar.json")
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cal, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)
