#!/usr/bin/env python3
"""Study Hub command line.

    python3 _study-hub/scripts/hub.py <command> [options]

    scan        find new / changed / moved / duplicate files
    info        pages (or slides, sheets) of a file, with text and picture counts
    text        print the text of a file, or of some pages
    chunks      cut a PDF into 10-page PDFs that can be viewed with the Read tool
    media       pull the pictures out of a PPTX / DOCX / XLSX
    image       give a viewable path for a photo (converts HEIC etc.)
    diff        what changed in a file since it was last summarized
    lint        check a summary against the paper format
    register    record a finished summary in the tracker
    skip        record a file that needs no summary
    mark        set summaries to handwritten / reviewed / summarized
    list        list the summaries in the tracker
    status      where am I, and a draft plan for the next 7 days
    quiz-log    record one quiz answer
    config      check and show the settings block in CLAUDE.md
    build       render changed PDFs and rebuild the dashboard
    pdf         render the illustrated PDFs (changed ones, or --force all)
    calendar    import Google Calendar events (JSON from the connector) for recommended writing times
    events      the hub's own "Study Hub:" calendar events checked against the plan, with the text for changes
    preview     render some summaries into cache.nosync/preview/ to check the layout (library untouched)
    clean       delete temporary page chunks and pictures

The rules live in CLAUDE.md in the University folder. This script never writes
outside _study-hub/.
"""
import argparse
import datetime
import difflib
import fnmatch
import hashlib
import json
import math
import os
import re
import shutil
import sys
import unicodedata

sys.dont_write_bytecode = True  # no __pycache__ folders in iCloud
SCRIPTS = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SCRIPTS)
import dashboard  # noqa: E402
import extract  # noqa: E402
import planner  # noqa: E402
import render  # noqa: E402

ROOT = os.path.realpath(os.environ.get("STUDY_HUB_ROOT") or os.path.dirname(os.path.dirname(SCRIPTS)))
HUB = os.path.join(ROOT, "_study-hub")
TRACKER = os.path.join(HUB, "tracker.json")
CACHE = os.path.join(HUB, "cache.nosync")
CONFIG_FILE = os.path.join(ROOT, "CLAUDE.md")

KINDS = ("lecture", "script", "exercise", "exam", "notes", "other")
DEFAULTS = {
    "default_language": "en", "languages": ["en", "de"],
    "daily_minutes": 60, "minutes_per_summary": 25, "minutes_per_review": 10, "stale_days": 5,
    "exam_period": None, "exams": {}, "subjects": [], "ignore": [], "calendar": {},
}
CONFIG_RE = re.compile(
    r"<!--\s*study-hub-config:start\s*-->\s*```json\s*\n(.*?)\n\s*```\s*<!--\s*study-hub-config:end\s*-->", re.S)
DATALESS = 0x40000000  # macOS: file content is still in iCloud


def die(msg):
    sys.exit("ERROR: " + msg)


def nfc(s):
    return unicodedata.normalize("NFC", s)


def today():
    forced = os.environ.get("STUDY_HUB_TODAY")
    return datetime.date.fromisoformat(forced) if forced else datetime.date.today()


def iso(d):
    return d.isoformat()


def days_since(datestr):
    return (today() - datetime.date.fromisoformat(datestr)).days if datestr else None


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


# ---------------------------------------------------------------- settings (CLAUDE.md)

def load_config():
    try:
        with open(CONFIG_FILE, encoding="utf-8") as f:
            text = f.read()
    except OSError:
        found = [p for p in (os.path.join(HUB, "CLAUDE.md"), os.path.join(ROOT, ".claude", "CLAUDE.md")) if os.path.exists(p)]
        die("CLAUDE.md not found in %s.%s Ask the student before moving it back to the University folder." % (
            ROOT, (" It is now at %s (moved?)." % os.path.relpath(found[0], ROOT)) if found else ""))
    m = CONFIG_RE.search(text)
    if not m:
        die("CLAUDE.md has no settings block (between the study-hub-config markers).")
    try:
        cfg = json.loads(m.group(1))
    except ValueError as e:
        die("The settings block in CLAUDE.md is not valid JSON: %s" % e)
    for k, v in DEFAULTS.items():
        cfg.setdefault(k, v)
    seen = set()
    for s in cfg["subjects"]:
        if not isinstance(s, dict) or not s.get("slug") or not s.get("name"):
            die("Every subject in CLAUDE.md needs a slug and a name.")
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", s["slug"]):
            die("Subject slug %r must be lower-case letters, digits and hyphens." % s["slug"])
        if s["slug"] in seen:
            die("Subject slug %r appears twice in CLAUDE.md." % s["slug"])
        seen.add(s["slug"])
        s.setdefault("short", s["name"])
        s.setdefault("folders", [])
    for slug in cfg["exams"]:
        if slug not in seen:
            die("Exam date for unknown subject %r in CLAUDE.md." % slug)
    return cfg


def subject_name(cfg, slug):
    for s in cfg["subjects"]:
        if s["slug"] == slug:
            return s["name"]
    return slug


def subject_for(rel, cfg):
    """Subject slug from the folder mapping (longest matching folder wins)."""
    best = None
    for s in cfg["subjects"]:
        for folder in s["folders"]:
            prefix = nfc(folder).strip("/") + "/"
            if rel.startswith(prefix) and (best is None or len(prefix) > best[0]):
                best = (len(prefix), s["slug"])
    return best[1] if best else None


def is_ignored(rel, cfg):
    name = os.path.basename(rel)
    for pattern in cfg["ignore"]:
        p = nfc(pattern)
        if p.endswith("/**"):
            p = p[:-2]
        if p.endswith("/"):
            if rel.startswith(p):
                return True
        elif rel == p:
            return True
        elif any(c in p for c in "*?"):
            if fnmatch.fnmatchcase(rel if "/" in p else name, p):
                return True
    return False


# ---------------------------------------------------------------- tracker

def load_tracker():
    tr = {"version": 1, "updated": None, "materials": {}, "skipped": {}, "quiz": []}
    if os.path.exists(TRACKER):
        try:
            with open(TRACKER, encoding="utf-8") as f:
                tr.update(json.load(f))
        except ValueError as e:
            die("tracker.json is damaged (%s). Fix the JSON or restore it from iCloud version history." % e)
    return tr


def save_tracker(tr):
    tr["updated"] = datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    os.makedirs(HUB, exist_ok=True)
    tmp = TRACKER + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(tr, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, TRACKER)


def to_rel(p):
    """Path of a study file, relative to the University folder."""
    candidates = [p] if os.path.isabs(p) else [os.path.join(ROOT, p), os.path.abspath(p)]
    for c in candidates:
        if os.path.exists(c):
            rel = os.path.relpath(os.path.realpath(c), ROOT)
            if rel.startswith(".."):
                die("%s is outside the University folder." % p)
            return nfc(rel)
    die("File not found: %s" % p)


def hub_rel(p):
    """Path of a generated file, relative to _study-hub/."""
    candidates = [p] if os.path.isabs(p) else [os.path.join(HUB, p), os.path.join(ROOT, p), os.path.abspath(p)]
    for c in candidates:
        if os.path.exists(c):
            rel = os.path.relpath(os.path.realpath(c), HUB)
            if not rel.startswith(".."):
                return nfc(rel)
    die("Not found inside _study-hub/: %s" % p)


def find_ids(tr, wanted):
    """Resolve full ids or unique beginnings of ids."""
    out = []
    for w in wanted:
        if w in tr["materials"]:
            out.append(w)
            continue
        hits = [mid for mid in tr["materials"] if mid.lower().startswith(w.lower())]
        if len(hits) != 1:
            die("%r matches %s. Use `hub.py list` to see the ids." % (
                w, "nothing" if not hits else "several: " + ", ".join(hits)))
        out.append(hits[0])
    return out


def sorted_materials(cfg, tr, subject=None):
    order = {s["slug"]: i for i, s in enumerate(cfg["subjects"])}
    rows = [(mid, m) for mid, m in tr["materials"].items() if subject in (None, m["subject"])]
    rows.sort(key=lambda r: (order.get(r[1]["subject"], 999), r[1].get("order", 0), r[1].get("label", ""), r[0]))
    return rows


# ---------------------------------------------------------------- scan

def walk(cfg):
    """All candidate files: ([(rel, full, stat)], [placeholder rel], ignored count)."""
    files, placeholders, ignored = [], [], 0
    for dirpath, dirnames, filenames in os.walk(ROOT):
        rel_dir = os.path.relpath(dirpath, ROOT)
        rel_dir = "" if rel_dir == "." else rel_dir
        dirnames[:] = sorted(d for d in dirnames
                             if not d.startswith(".") and not (rel_dir == "" and d == "_study-hub"))
        for fn in sorted(filenames):
            if fn.startswith(".") and fn.endswith(".icloud"):
                real = nfc(os.path.join(rel_dir, fn[1:-len(".icloud")]))
                if not is_ignored(real, cfg):
                    placeholders.append(real)
                continue
            if fn.startswith(".") or fn.startswith("~$") or fn == "Icon\r":
                continue
            rel = nfc(os.path.join(rel_dir, fn))
            if rel in ("CLAUDE.md", "CLAUDE.local.md"):
                continue
            full = os.path.join(dirpath, fn)
            if os.path.islink(full):
                continue
            if is_ignored(rel, cfg):
                ignored += 1
                continue
            try:
                st = os.stat(full)
            except OSError:
                continue
            if getattr(st, "st_flags", 0) & DATALESS:
                placeholders.append(rel)
                continue
            files.append((rel, full, st))
    return files, placeholders, ignored


def scan(cfg, tr, apply=True):
    """Compare the folder with the tracker. With apply, moves/duplicates/unreadable files are recorded."""
    try:
        import pypdf  # noqa: F401
    except ImportError:
        die("pypdf is missing. Install it once with: python3 -m pip install --user pypdf")
    if not apply:
        tr = json.loads(json.dumps(tr))
    res = {"new": [], "changed": [], "moved": [], "duplicates": [], "unreadable": [],
           "placeholders": [], "missing": [], "unchanged": 0, "ignored": 0, "dirty": False}
    known, owners = {}, {}
    for mid, m in tr["materials"].items():
        for s in m["sources"]:
            known.setdefault(s["path"], []).append(s)
            owners.setdefault(s["path"], []).append(mid)
    for p, s in tr["skipped"].items():
        known.setdefault(p, []).append(s)

    files, placeholders, res["ignored"] = walk(cfg)
    present = set(placeholders)
    fresh = []
    for rel, full, st in files:
        present.add(rel)
        recs = known.get(rel)
        if not recs:
            fresh.append((rel, full, st, None))
            continue
        if st.st_size == recs[0].get("size") and int(st.st_mtime) == recs[0].get("mtime"):
            res["unchanged"] += 1
            continue
        h = sha256(full)
        if h == recs[0].get("hash"):
            for r in recs:
                r["size"], r["mtime"] = st.st_size, int(st.st_mtime)
            res["dirty"] = True
            res["unchanged"] += 1
        elif rel not in owners:
            del tr["skipped"][rel]          # a skipped file was replaced: look at it again
            del known[rel]
            res["dirty"] = True
            fresh.append((rel, full, st, h))
        else:
            res["changed"].append({"path": rel, "hash": h, "materials": owners[rel],
                                   "subject": tr["materials"][owners[rel][0]]["subject"]})

    by_hash = {}
    for p, recs in known.items():
        by_hash.setdefault(recs[0].get("hash"), []).append(p)
    new_by_hash = {}

    def record_skip(rel, st, h, reason, **extra):
        tr["skipped"][rel] = dict({"hash": h, "size": st.st_size, "mtime": int(st.st_mtime),
                                   "reason": reason, "date": iso(today())}, **extra)
        res["dirty"] = True

    for rel, full, st, h in fresh:
        h = h or sha256(full)
        same = by_hash.get(h, [])
        gone = [p for p in same if p not in present]
        if gone:
            old = gone[0]
            for mid in owners.get(old, []):
                for s in tr["materials"][mid]["sources"]:
                    if s["path"] == old:
                        s.update(path=rel, size=st.st_size, mtime=int(st.st_mtime))
            if old in tr["skipped"]:
                moved = tr["skipped"].pop(old)
                moved.update(size=st.st_size, mtime=int(st.st_mtime))
                tr["skipped"][rel] = moved
            known[rel] = known.pop(old)
            if old in owners:
                owners[rel] = owners.pop(old)
            by_hash[h] = [p for p in same if p != old] + [rel]
            res["moved"].append({"from": old, "to": rel, "materials": owners.get(rel, [])})
            res["dirty"] = True
            continue
        twin = same[0] if same else new_by_hash.get(h)
        if twin:
            res["duplicates"].append({"path": rel, "same_as": twin})
            record_skip(rel, st, h, "duplicate", same_as=twin)
            continue
        ext = extract.ext_of(rel)
        if ext not in extract.SUPPORTED:
            res["unreadable"].append({"path": rel, "reason": "unsupported", "note": "file type %s" % (ext or "(none)")})
            record_skip(rel, st, h, "unsupported", note="file type %s" % (ext or "(none)"))
            continue
        pages = None
        if ext == ".pdf":
            try:
                pages = extract.page_count(full)
            except extract.Locked as e:
                res["unreadable"].append({"path": rel, "reason": "locked", "note": str(e)})
                record_skip(rel, st, h, "locked", note=str(e))
                continue
            except extract.ExtractError as e:
                res["unreadable"].append({"path": rel, "reason": "unreadable", "note": str(e)})
                record_skip(rel, st, h, "unreadable", note=str(e))
                continue
        new_by_hash[h] = rel
        res["new"].append({"path": rel, "hash": h, "size": st.st_size, "ext": ext, "pages": pages,
                           "subject": subject_for(rel, cfg)})

    for p in sorted(known):
        if p in present:
            continue
        if p not in owners:
            tr["skipped"].pop(p, None)      # a skipped file was deleted: forget it
            res["dirty"] = True
            continue
        h = known[p][0].get("hash")
        twin = next((q for q, s in tr["skipped"].items()
                     if s.get("reason") == "duplicate" and s.get("hash") == h and q in present), None)
        if twin:                            # the original was deleted, its duplicate lives on
            rec = tr["skipped"].pop(twin)
            for mid in owners[p]:
                for s in tr["materials"][mid]["sources"]:
                    if s["path"] == p:
                        s.update(path=twin, size=rec.get("size"), mtime=rec.get("mtime"))
            res["moved"].append({"from": p, "to": twin, "materials": owners[p]})
            res["dirty"] = True
        else:
            res["missing"].append({"path": p, "materials": owners[p]})
    res["placeholders"] = sorted(p for p in placeholders if p not in known)
    res["partial"] = partly_covered(tr)
    if apply and res["dirty"]:
        save_tracker(tr)
    return res


def partly_covered(tr):
    """PDFs that were split into several summaries (--pages, or 'file::pages' per source)
    where some pages have no summary yet."""
    by_path = {}
    for m in tr["materials"].values():
        single = len(m["sources"]) == 1
        for s in m["sources"]:
            pages = s.get("pages") or (m.get("pages") if single else None)
            by_path.setdefault(s["path"], []).append((pages, s.get("page_count"), m["subject"]))
    out = []
    for path, entries in sorted(by_path.items()):
        total = entries[0][1]
        if not total or any(pages is None for pages, _, _ in entries):
            continue
        covered = set()
        try:
            for pages, _, _ in entries:
                covered.update(extract.parse_pages(pages, total))
        except ValueError:
            continue
        missing = [n for n in range(1, total + 1) if n not in covered]
        if missing:
            out.append({"path": path, "missing": ranges(missing), "subject": entries[0][2]})
    return out


def pending_by_subject(res):
    """{subject slug or None: [paths]} of files that still need a summary."""
    out = {}
    for item in res["new"] + res["changed"]:
        out.setdefault(item.get("subject"), []).append(item["path"])
    for item in res.get("partial", []):
        out.setdefault(item["subject"], []).append("%s (pages %s)" % (item["path"], item["missing"]))
    return out


def draft_lists(cfg, tr):
    """(queue, stale, mixed, reviews): the handwriting order used by status, the plan and the dashboard."""
    stale_days = cfg["stale_days"]
    queue = handwrite_queue(cfg, tr)
    stale = [(mid, m) for mid, m in queue if (days_since(m.get("summarized")) or 0) > stale_days]

    # Turn order: exam date first, then the subject he handwrote longest ago (never = first), then the bigger backlog.
    # So the rotation goes on where it stopped: following the plan leaves the coming days (and his Study Hub events) as they are.
    last = {}
    for m in tr["materials"].values():
        if m.get("handwritten"):
            last[m["subject"]] = max(last.get(m["subject"], ""), m["handwritten"])

    def urgency(slug):
        exam = cfg["exams"].get(slug)
        return (exam or "9999", last.get(slug, ""), -sum(1 for _, m in stale if m["subject"] == slug),
                -sum(1 for _, m in queue if m["subject"] == slug))
    per_subject = {}
    for mid, m in queue:
        per_subject.setdefault(m["subject"], []).append((mid, m))
    turn = sorted(per_subject, key=urgency)
    mixed = []
    while any(per_subject.values()):
        for slug in turn:
            if per_subject[slug]:
                mixed.append(per_subject[slug].pop(0))
    weak = weak_topics(tr)
    reviews = []
    weak_ids = [w["material"] for w in weak if w["material"] in tr["materials"]]
    for mid in dict.fromkeys(weak_ids):
        reviews.append((mid, tr["materials"][mid], "weak topic"))
    due = [(mid, m) for mid, m in tr["materials"].items()
           if m.get("handwritten") and not m.get("reviewed") and mid not in weak_ids and (days_since(m["handwritten"]) or 0) >= 3]
    due.sort(key=lambda r: r[1]["handwritten"])
    reviews += [(mid, m, "handwritten %s, never reviewed" % m["handwritten"]) for mid, m in due]
    return queue, stale, mixed, reviews


def calendar_plan(cfg, tr):
    """Recommended writing times for the next 7 days, or (None, None) without calendar data."""
    cal = planner.load(HUB)
    if not cal or not planner.settings(cfg).get("enabled", True):
        return None, None
    _, _, mixed, reviews = draft_lists(cfg, tr)
    plan = planner.make_plan(cfg, cal, mixed, reviews, today(), datetime.datetime.now(), used_today=minutes_done_today(cfg, tr))
    check_hub_events(cfg, tr, plan)
    return plan, cal


def minutes_done_today(cfg, tr):
    """Minutes of handwriting and review already marked for today (the plan does not add a second day's work)."""
    t0 = iso(today())
    per, rev = int(cfg.get("minutes_per_summary", 25)), int(cfg.get("minutes_per_review", 10))
    used = 0
    for m in tr["materials"].values():
        if m.get("handwritten") == t0:
            used += per * m.get("sheets", 1)
        if m.get("reviewed") == t0:
            used += rev
    return used


NUM_WORDS = ["no", "one", "two", "three", "four", "five", "six"]


def and_join(xs):
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1]


def hub_event_text(cfg, tr, items):
    """(title, description) of the hub's own calendar event for these plan items, in the format of the first
    events (25 Nov 2026), e.g. title 'Study Hub: write Math Ch 1a + Chem L1'."""
    subj = {s["slug"]: s for s in cfg["subjects"]}

    def name(t, field):
        m = tr["materials"][t["id"]]
        return ("%s %s" % (subj.get(m["subject"], {}).get(field) or m["subject"], m.get("label") or "")).strip()

    def block(ts, verb):
        n, mins = len(ts), sorted({t["min"] for t in ts})
        head = "%s %s paper version%s (page 1 of %s PDF)" % (verb, NUM_WORDS[n] if n < len(NUM_WORDS) else n,
                                                            "s" if n > 1 else "", "each" if n > 1 else "the")
        if len(mins) == 1:
            head += ", about %d minutes%s" % (mins[0], " each" if n > 1 else "")
        return [head + ":"] + ["• %s: %s%s" % (name(t, "name"), tr["materials"][t["id"]].get("title") or "",
                                              "" if len(mins) == 1 else " (%d min)" % t["min"]) for t in ts]

    writes = [t for t in items if t["kind"] == "write"]
    revs = [t for t in items if t["kind"] != "write"]
    parts, done, lines = [], [], []
    for ts, verb, did, word in ((writes, "Handwrite", "wrote", "write"), (revs, "Review", "reviewed", "review")):
        if ts:
            parts.append(word + " " + " + ".join(name(t, "short") for t in ts))
            done.append(did + " " + and_join([name(t, "short") for t in ts]))
            lines += ([""] if lines else []) + block(ts, verb)
    title = "Study Hub: " + ", ".join(parts)
    return title, "\n".join(lines) + "\n\nAfterwards tell Claude: /done " + ", ".join(done) + "\nPlanned by Study Hub."


def norm_title(s):
    return re.sub(r"\s+", " ", s or "").strip().lower()


def check_hub_events(cfg, tr, plan):
    """Compare the hub's own 'Study Hub:' events with the plan. Sets ev["state"]: ok, update (other sheets now),
    empty (nothing left to write in it) or clash (another event overlaps it now), and ev["want"] = the fitting title."""
    for d in plan or []:
        for ev in d.get("events", []):
            if ev.get("title") is None:
                continue  # stored before titles were kept: checked after the next calendar refresh
            items = [t for t in ev["items"] if t["id"] in tr["materials"]]
            ev["want"] = hub_event_text(cfg, tr, items)[0] if items else None
            if ev.get("clash"):
                ev["state"] = "clash"
            elif not items:
                ev["state"] = "empty"
            else:
                ev["state"] = "ok" if norm_title(ev["want"]) == norm_title(ev["title"]) else "update"
            for se in d["sessions"]:
                if se.get("event_id") and se["event_id"] == ev["id"]:
                    se["event_ok"] = ev["state"] == "ok"


def off_events(plan):
    """[(day, ev)] for the hub's own events that no longer fit the plan."""
    return [(d, ev) for d in plan or [] for ev in d.get("events", []) if ev.get("state") not in (None, "ok")]


def event_problem(ev):
    return {"update": 'now "%s"' % ev.get("want"), "empty": "nothing left to write in it (delete it?)",
            "clash": "another event overlaps it now (move or delete it?)"}[ev["state"]]


def render_pdfs(cfg, tr, force=False, only=None, quiet=False):
    try:
        rep = render.render_library(HUB, cfg, tr, force=force, only=only, quiet=quiet)
    except Exception as e:  # the dashboard must still be built
        print("   warning: the PDFs could not be rendered: %s" % e)
        return None
    if rep and rep["jobs"] and not quiet:
        print("PDFs rendered: %d%s" % (rep["rendered"], (", failed: %d" % rep["failed"]) if rep["failed"] else ""))
    return rep


def rebuild(cfg, tr, quiet=False):
    res = scan(cfg, tr, apply=False)
    render_pdfs(cfg, tr, quiet=quiet)
    plan, cal = calendar_plan(cfg, tr)
    extra = {"pdf": render.load_manifest(HUB).get("items", {}), "plan": plan,
             "calendar": {k: cal[k] for k in ("checked", "from", "to")} if cal else None}
    out = dashboard.build(HUB, cfg, tr, pending_by_subject(res), weak_topics(tr), today(), extra)
    if not quiet:
        print("Dashboard rebuilt: %s" % os.path.relpath(out, ROOT))
    return res


def cmd_scan(a):
    cfg, tr = load_config(), load_tracker()
    res = scan(cfg, tr, apply=not a.dry_run)
    print("STUDY HUB SCAN  %s" % iso(today()))
    print("%d already known and unchanged, %d ignored by the ignore list" % (res["unchanged"], res["ignored"]))
    if res["new"]:
        print("\nNEW: %d file(s) to summarize" % len(res["new"]))
        groups = {}
        for f in res["new"]:
            groups.setdefault(f["subject"], []).append(f)
        for s in [x["slug"] for x in cfg["subjects"]] + [None]:
            if s not in groups:
                continue
            pages = sum(f["pages"] or 0 for f in groups[s])
            head = "%s  (%s)" % (s, subject_name(cfg, s)) if s else "?  NO SUBJECT MAPPING: decide from the content, or ask"
            print("  %s: %d file(s)%s" % (head, len(groups[s]), ", %d PDF pages" % pages if pages else ""))
            for f in groups[s]:
                size = "%d p" % f["pages"] if f["pages"] else "%.0f KB" % (f["size"] / 1024.0)
                print("    [%s, %s]  %s" % (f["ext"].lstrip("."), size, f["path"]))
    if res["changed"]:
        print("\nCHANGED: %d file(s) with new content at the same path (re-summarize, say what is new)" % len(res["changed"]))
        for f in res["changed"]:
            print("    %s\n      summaries: %s\n      see changes: hub.py diff \"%s\"" % (f["path"], ", ".join(f["materials"]), f["path"]))
    if res["moved"]:
        print("\nMOVED OR RENAMED: %d file(s). Tracker updated, nothing to re-summarize." % len(res["moved"]))
        for f in res["moved"]:
            print("    %s\n      -> %s" % (f["from"], f["to"]))
    if res["duplicates"]:
        print("\nDUPLICATES: %d file(s) skipped (same content as another file). Tell the user." % len(res["duplicates"]))
        for f in res["duplicates"]:
            print("    %s\n      = %s" % (f["path"], f["same_as"]))
    if res["unreadable"]:
        print("\nCOULD NOT READ: %d file(s). Recorded, list them in the report." % len(res["unreadable"]))
        for f in res["unreadable"]:
            print("    [%s] %s  (%s)" % (f["reason"], f["path"], f["note"]))
    if res["placeholders"]:
        print("\nNOT DOWNLOADED FROM ICLOUD: %d file(s) skipped. Tell the user to download them." % len(res["placeholders"]))
        for p in res["placeholders"]:
            print("    %s" % p)
    if res["partial"]:
        print("\nPARTLY SUMMARIZED: %d file(s) have pages without a summary. Finish them." % len(res["partial"]))
        for f in res["partial"]:
            print("    %s\n      pages without a summary: %s" % (f["path"], f["missing"]))
    if res["missing"]:
        print("\nMISSING: %d summarized file(s) are no longer in the folder (summaries are kept)." % len(res["missing"]))
        for f in res["missing"]:
            print("    %s  (summaries: %s)" % (f["path"], ", ".join(f["materials"])))
    if not any(res[k] for k in ("new", "changed", "moved", "duplicates", "unreadable", "placeholders", "missing", "partial")):
        print("\nNothing new.")
    if a.dry_run:
        print("\n(dry run: tracker not changed)")


# ---------------------------------------------------------------- reading files

def cache_dir(kind, rel):
    return os.path.join(CACHE, kind, hashlib.sha1(rel.encode("utf-8")).hexdigest()[:10])


def cmd_info(a):
    rel = to_rel(a.file)
    try:
        d = extract.info(os.path.join(ROOT, rel))
    except extract.ExtractError as e:
        die("%s: %s" % (rel, e))
    print("File: %s" % rel)
    print("Type: %s, %s %s(s)" % (d["type"], d["count"], d["unit"]))
    if d["note"]:
        print(d["note"])
    if d["rows"] and d["unit"] in ("page", "slide", "sheet"):
        print("\n%s: characters of text / pictures" % d["unit"])
        cells = ["%4d: %5d /%2d" % r for r in d["rows"]]
        for i in range(0, len(cells), 5):
            print("  " + "   ".join(cells[i:i + 5]))
        thin = [r[0] for r in d["rows"] if r[1] < 200]
        pics = [r[0] for r in d["rows"] if r[2]]
        if d["unit"] == "page":
            print("\nPages with little text (under 200 characters, must be viewed): %s" % (ranges(thin) or "none"))
            print("Pages with pictures (view them when the picture carries content): %s" % (ranges(pics) or "none"))
            print("View pages: hub.py chunks \"%s\" [--pages 1-20], then open each chunk with the Read tool." % rel)
        elif d["unit"] == "slide" and pics:
            print("\nSlides with pictures: %s. See them with: hub.py media \"%s\"" % (ranges(pics), rel))


def ranges(nums):
    out, start, prev = [], None, None
    for n in nums:
        if start is None:
            start = prev = n
        elif n == prev + 1:
            prev = n
        else:
            out.append((start, prev))
            start = prev = n
    if start is not None:
        out.append((start, prev))
    return ", ".join("%d" % a if a == b else "%d-%d" % (a, b) for a, b in out)


def cmd_text(a):
    rel = to_rel(a.file)
    try:
        parts = extract.text(os.path.join(ROOT, rel), a.pages)
    except extract.ExtractError as e:
        die("%s: %s" % (rel, e))
    for label, body in parts:
        print("=== %s ===" % label)
        print(body if body.strip() else "[no text on this %s: view it]" % label.split()[0].rstrip("."))
        print()


def cmd_chunks(a):
    rel = to_rel(a.file)
    if extract.ext_of(rel) != ".pdf":
        die("chunks works for PDFs. Use `text` or `media` for other files.")
    out = cache_dir("chunks", rel)
    try:
        parts = extract.chunks(os.path.join(ROOT, rel), out, a.pages, a.size)
    except extract.ExtractError as e:
        die("%s: %s" % (rel, e))
    print("Open each of these with the Read tool (they are temporary, `hub.py clean` deletes them):")
    for path, first, last in parts:
        print("  pages %d-%d: %s" % (first, last, path))


def cmd_media(a):
    rel = to_rel(a.file)
    try:
        items = extract.media(os.path.join(ROOT, rel), cache_dir("media", rel))
    except extract.ExtractError as e:
        die("%s: %s" % (rel, e))
    if not items:
        print("No pictures in this file.")
    for label, path, note in items:
        print("  %s: %s" % (label, path or note))


def cmd_image(a):
    rel = to_rel(a.file)
    try:
        print(extract.viewable_image(os.path.join(ROOT, rel), cache_dir("img", rel)))
    except extract.ExtractError as e:
        die("%s: %s" % (rel, e))


def text_cache(h):
    return os.path.join(CACHE, "text", h[:16] + ".txt")


def cache_text(rel, h):
    """Keep the text of a summarized file so a later change can be diffed."""
    target = text_cache(h)
    if os.path.exists(target) or extract.ext_of(rel) in extract.IMAGE_EXT:
        return
    try:
        body = extract.full_text(os.path.join(ROOT, rel))
    except Exception:
        return
    os.makedirs(os.path.dirname(target), exist_ok=True)
    with open(target, "w", encoding="utf-8") as f:
        f.write(body)


def cmd_diff(a):
    rel = to_rel(a.file)
    tr = load_tracker()
    old = None
    for m in tr["materials"].values():
        for s in m["sources"]:
            if s["path"] == rel:
                old = s
    if old is None:
        die("%s is not in the tracker yet." % rel)
    if sha256(os.path.join(ROOT, rel)) == old["hash"]:
        print("No change: the file is identical to the summarized version.")
        return
    if not os.path.exists(text_cache(old["hash"])):
        print("The text of the old version was not kept. Compare the new file with the existing summary instead.")
        return
    with open(text_cache(old["hash"]), encoding="utf-8") as f:
        before = f.read().splitlines()
    try:
        after = extract.full_text(os.path.join(ROOT, rel)).splitlines()
    except extract.ExtractError as e:
        die("%s: %s" % (rel, e))
    lines = list(difflib.unified_diff(before, after, "old version", "new version", n=1, lineterm=""))
    if not lines:
        print("The text is identical; only layout or pictures changed. View the pages to see what is different.")
        return
    added = sum(1 for x in lines if x.startswith("+") and not x.startswith("+++"))
    removed = sum(1 for x in lines if x.startswith("-") and not x.startswith("---"))
    print("%d line(s) added, %d removed. (=== markers show the page or slide.)\n" % (added, removed))
    print("\n".join(lines))


def cmd_clean(a):
    for kind in ("chunks", "media", "img", "render", "preview"):
        shutil.rmtree(os.path.join(CACHE, kind), ignore_errors=True)
    print("Temporary files deleted.")


# ---------------------------------------------------------------- lint

SECTIONS = [
    ("core", "Core idea", ("core idea", "kernidee")),
    ("terms", "Key terms", ("key terms", "schlüsselbegriffe", "methods needed", "benötigte methoden")),
    ("models", "Models / frameworks / formulas", ("models", "modelle", "solution approach", "lösungsansatz")),
    ("connections", "Connections", ("connections", "verbindungen")),
    ("exam", "Exam check", ("exam check", "prüfungscheck")),
]
WORD_RE = re.compile(r"[^\W_]+(?:[-'’./][^\W_]+)*")
EMOJI_RE = re.compile("[\U0001F000-\U0001FAFF☀-⛿️‍]")
BULLET_RE = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+")


def count_words(text):
    return len(WORD_RE.findall(text))


def lint(path, sheets=1, exam=False):
    """Check a summary. Returns (errors, warnings, words in the paper version)."""
    with open(path, encoding="utf-8") as f:
        md = f.read()
    errors, warnings = [], []
    a, b = dashboard.split_parts(md)
    if a is None:
        return ["no '# PART A: PAPER VERSION' heading (German: '# TEIL A: PAPIERVERSION')"], warnings, 0
    if b is None:
        errors.append("no '# PART B' heading")
    lines = a.splitlines()
    words = count_words(a)
    limit = 1050 if exam else 350 * sheets
    if words > limit:
        errors.append("paper version has %d words, the limit is %d%s" % (
            words, limit, "" if exam or sheets > 1 else " (shorten it, or use --sheets 2 only if the material truly needs two pages)"))
    elif not exam and words < 150:
        warnings.append("paper version has only %d words" % words)
    if EMOJI_RE.search(a):
        errors.append("paper version contains an emoji or pictograph")
    in_code = False
    for line in lines:
        s = line.strip()
        if s.startswith("```"):
            in_code = not in_code
            continue
        if in_code or not s:
            continue
        if s.startswith("|") and s.endswith("|") and len(s) > 1:
            cols = len(s[1:-1].split("|"))
            if cols > 3:
                errors.append("table with %d columns (max 3): %s" % (cols, s[:60]))
                break
        n = count_words(s)
        if BULLET_RE.match(line):
            if n > 30:
                warnings.append("long bullet (%d words), split it: %s..." % (n, s[:50]))
        elif n > 25 and not s.startswith(("#", "|", ">")):
            warnings.append("paragraph (%d words), use short bullets: %s..." % (n, s[:50]))
    if exam:
        return errors, warnings, words

    nonempty = [x.strip() for x in lines if x.strip()]
    title = nonempty[0].strip("*").strip() if nonempty else ""
    if title.count("|") != 3:
        errors.append("first line must be the title line 'Subject | Lecture nr | Topic | Date', found: %s" % (title[:70] or "(nothing)"))
    found = []
    for i, line in enumerate(lines):
        if line.startswith("## "):
            head = line[3:].strip().lower()
            key = next((k for k, _, names in SECTIONS if any(head.startswith(x) for x in names)), None)
            if key is None:
                errors.append("unexpected section in the paper version: '%s'" % line[3:].strip())
            else:
                found.append((key, i))
    keys = [k for k, _ in found]
    want = [k for k, _, _ in SECTIONS]
    missing = [name for k, name, _ in SECTIONS if k not in keys]
    if missing:
        errors.append("missing section(s): %s" % ", ".join(missing))
    elif keys != want:
        errors.append("sections must come in this order: %s" % ", ".join(name for _, name, _ in SECTIONS))
    if "terms" in keys:
        start = dict(found)["terms"]
        end = min([i for _, i in found if i > start] or [len(lines)])
        n = sum(1 for x in lines[start + 1:end] if re.match(r"^[-*+]\s+", x))
        if n > 8:
            errors.append("%d key terms (max 8)" % n)
    return errors, warnings, words


def cmd_lint(a):
    bad = False
    for p in a.summary:
        rel = hub_rel(p)
        errors, warnings, words = lint(os.path.join(HUB, rel), a.sheets, a.exam)
        state = "FAIL" if errors else "ok"
        print("%s  %s  (%d words in the paper version)" % (state, rel, words))
        for e in errors:
            print("   error: %s" % e)
        for w in warnings:
            print("   note:  %s" % w)
        bad = bad or bool(errors)
    sys.exit(1 if bad else 0)


# ---------------------------------------------------------------- tracker commands

SOURCE_PAGES_RE = re.compile(r"^(.*?)::\s*(\d+(?:\s*-\s*\d+)?(?:\s*,\s*\d+(?:\s*-\s*\d+)?)*)\s*$")


def split_source(src):
    """'Chemistry/notes.pdf::27-34' -> ('Chemistry/notes.pdf', '27-34'); a plain path -> (path, None)."""
    m = SOURCE_PAGES_RE.match(src)
    return (m.group(1), re.sub(r"\s+", "", m.group(2))) if m else (src, None)


def cmd_register(a):
    cfg, tr = load_config(), load_tracker()
    summary = hub_rel(a.summary)
    m = re.fullmatch(r"subjects/([^/]+)/summaries/([^/]+)\.md", summary)
    if not m or m.group(2).endswith(".de"):
        die("--summary must be the English file: subjects/<subject>/summaries/<name>.md")
    slug, name = m.group(1), m.group(2)
    if slug not in [s["slug"] for s in cfg["subjects"]]:
        die("Subject %r is not in the settings block of CLAUDE.md. Add it there first (ask the user before creating a subject)." % slug)
    if a.date:
        try:
            datetime.date.fromisoformat(a.date)
        except ValueError:
            die("--date must look like 2026-10-26")
    mid = "%s/%s" % (slug, name)

    problems = False
    german = os.path.join(HUB, summary[:-3] + ".de.md")
    report = []
    for label, path in (("EN", os.path.join(HUB, summary)), ("DE", german)):
        if not os.path.exists(path):
            print("   error: the German version is missing: %s" % os.path.relpath(path, HUB))
            problems = True
            continue
        errors, warnings, words = lint(path, a.sheets)
        report.append("%s %d words" % (label, words))
        for e in errors:
            print("   error (%s): %s" % (label, e))
        for w in warnings:
            print("   note (%s):  %s" % (label, w))
        problems = problems or bool(errors)
    if problems and not a.force:
        die("Not registered. Fix the summary and run register again.")

    sources = []
    for src in a.source:
        src, src_pages = split_source(src)
        rel = to_rel(src)
        if is_ignored(rel, cfg):
            print("   note: %s is on the ignore list" % rel)
        full = os.path.join(ROOT, rel)
        st = os.stat(full)
        h = sha256(full)
        src_rec = {"path": rel, "hash": h, "size": st.st_size, "mtime": int(st.st_mtime)}
        if src_pages:
            src_rec["pages"] = src_pages
        if extract.ext_of(rel) == ".pdf":
            try:
                src_rec["page_count"] = extract.page_count(full)
            except extract.ExtractError:
                pass
        sources.append(src_rec)
        cache_text(rel, h)
        tr["skipped"].pop(rel, None)

    old = tr["materials"].get(mid)
    rec = {
        "subject": slug, "kind": a.kind, "label": a.label, "order": a.order,
        "title": a.title, "title_de": a.title_de, "date": a.date, "pages": a.pages, "sheets": a.sheets,
        "summary": summary, "sources": sources,
        "status": "summarized", "summarized": iso(today()), "handwritten": None, "reviewed": None, "review_count": 0,
    }
    what = "new"
    if old:
        what = "updated"
        rec["history"] = old.get("history", [])
        changed = sorted(s["hash"] for s in old["sources"]) != sorted(s["hash"] for s in sources)
        if changed:
            rec["history"].append({"date": iso(today()), "old_sources": old["sources"],
                                   "status_before": old.get("status"), "note": a.note or ""})
        if a.keep_status or not changed:
            for k in ("status", "summarized", "handwritten", "reviewed", "review_count", "update_note", "prev_handwritten"):
                if k in old:
                    rec[k] = old[k]
        else:
            rec["update_note"] = a.note or "The original file changed."
            rec["prev_handwritten"] = old.get("handwritten")
            what = "updated, back to 'to handwrite'"
    tr["materials"][mid] = rec
    save_tracker(tr)
    print("Registered %s (%s). Paper version: %s." % (mid, what, ", ".join(report)))
    rebuild(cfg, tr)


def cmd_skip(a):
    cfg, tr = load_config(), load_tracker()
    for p in a.path:
        rel = to_rel(p)
        full = os.path.join(ROOT, rel)
        st = os.stat(full)
        tr["skipped"][rel] = {"hash": sha256(full), "size": st.st_size, "mtime": int(st.st_mtime),
                              "reason": a.reason, "note": a.note or "", "date": iso(today())}
        print("Skipped: %s (%s)" % (rel, a.reason))
    save_tracker(tr)
    rebuild(cfg, tr)


def cmd_mark(a):
    cfg, tr = load_config(), load_tracker()
    if a.subject:
        if a.subject not in [s["slug"] for s in cfg["subjects"]]:
            die("Unknown subject %r." % a.subject)
        ids = [mid for mid, _ in sorted_materials(cfg, tr, a.subject)]
        if a.only:
            ids = [i for i in ids if tr["materials"][i]["status"] == a.only]
    else:
        ids = find_ids(tr, a.ids)
    if not ids:
        die("Nothing to mark. Give ids (see `hub.py list`) or --subject.")
    date = a.date or iso(today())
    try:
        datetime.date.fromisoformat(date)
    except ValueError:
        die("--date must look like 2026-11-12")
    for mid in ids:
        m = tr["materials"][mid]
        note = ""
        if a.status == "handwritten":
            m["handwritten"] = date
            if m["status"] == "summarized":
                m["status"] = "handwritten"
            m.pop("update_note", None)
            m.pop("prev_handwritten", None)
        elif a.status == "reviewed":
            if not m.get("handwritten"):
                m["handwritten"] = date
                note = " (was not marked handwritten yet: set that too)"
            m["reviewed"] = date
            m["review_count"] = m.get("review_count", 0) + 1
            m["status"] = "reviewed"
            m.pop("update_note", None)
            m.pop("prev_handwritten", None)
        else:
            m.update(status="summarized", handwritten=None, reviewed=None, review_count=0)
        print("%s -> %s%s" % (mid, a.status, note))
    save_tracker(tr)
    rebuild(cfg, tr)


def cmd_list(a):
    cfg, tr = load_config(), load_tracker()
    rows = sorted_materials(cfg, tr, a.subject)
    if a.status:
        rows = [r for r in rows if r[1]["status"] == a.status]
    if not rows:
        print("No summaries%s." % (" for that filter" if (a.subject or a.status) else " yet"))
        return
    current = None
    for mid, m in rows:
        if m["subject"] != current:
            current = m["subject"]
            print("\n%s  (%s)" % (current, subject_name(cfg, current)))
        print("  %-44s %-6s %-11s sum %s  hand %s  rev %s  | %s" % (
            mid, m.get("label") or "", m["status"], m.get("summarized") or "-", m.get("handwritten") or "-",
            m.get("reviewed") or "-", m.get("title") or ""))
        if a.sources:
            for s in m["sources"]:
                print("      source: %s%s" % (s["path"], "  (pages %s)" % s["pages"] if s.get("pages") else ""))


def weak_topics(tr):
    """Topics where the last three quiz answers score under 60 percent."""
    score = {"correct": 1.0, "partial": 0.5, "wrong": 0.0}
    topics = {}
    for q in tr.get("quiz", []):
        key = (q.get("subject"), (q.get("topic") or "").strip().lower())
        topics.setdefault(key, []).append(q)
    out = []
    for (subject, _), answers in topics.items():
        last = answers[-3:]
        ratio = sum(score.get(x.get("result"), 0) for x in last) / len(last)
        if ratio < 0.6:
            out.append({"subject": subject, "topic": answers[-1].get("topic"), "material": answers[-1].get("material"),
                        "n": len(answers), "right": sum(1 for x in answers if x.get("result") == "correct"),
                        "ratio": round(ratio, 2), "last": answers[-1].get("result"), "last_date": answers[-1].get("date")})
    out.sort(key=lambda w: (w["ratio"], w["last_date"] or ""))
    return out


def cmd_quiz_log(a):
    cfg, tr = load_config(), load_tracker()
    mid = find_ids(tr, [a.material])[0]
    tr["quiz"].append({"date": iso(today()), "subject": tr["materials"][mid]["subject"], "material": mid,
                       "topic": a.topic.strip(), "result": a.result})
    save_tracker(tr)
    print("Logged: %s / %s -> %s" % (mid, a.topic.strip(), a.result))
    rebuild(cfg, tr, quiet=True)


def handwrite_queue(cfg, tr):
    """Summaries not handwritten yet: oldest first; summarized on the same day -> take turns
    through the subjects, each subject in lecture order."""
    subject_order = {s["slug"]: i for i, s in enumerate(cfg["subjects"])}
    rank, count = {}, {}
    for mid, m in sorted_materials(cfg, tr):
        if not m.get("handwritten"):
            count[m["subject"]] = count.get(m["subject"], 0) + 1
            rank[mid] = count[m["subject"]]
    rows = [(mid, m) for mid, m in tr["materials"].items() if not m.get("handwritten")]
    rows.sort(key=lambda r: (r[1].get("summarized") or "", rank[r[0]], subject_order.get(r[1]["subject"], 999)))
    return rows


def cmd_status(a):
    cfg, tr = load_config(), load_tracker()
    res = rebuild(cfg, tr, quiet=True)
    pending = pending_by_subject(res)
    now = today()
    stale_days, per, rev = cfg["stale_days"], cfg["minutes_per_summary"], cfg["minutes_per_review"]
    daily = cfg["daily_minutes"]
    print("STUDY HUB STATUS  %s" % now.strftime("%A %d %B %Y"))
    print("Settings: %d min a day, about %d min per handwritten sheet, %d min per review" % (daily, per, rev))
    print("Exam period: %s" % (cfg["exam_period"] or "not set (ask the user, then put it in CLAUDE.md)"))

    print("\nSUBJECTS  (total = summaries + files not summarized yet)")
    print("  %-22s %5s %5s %5s %5s %8s %6s  %-11s %s" % ("subject", "total", "summ", "hand", "rev", "waiting", "stale", "last update", "exam"))
    for s in cfg["subjects"]:
        ms = [m for m in tr["materials"].values() if m["subject"] == s["slug"]]
        waiting = [m for m in ms if not m.get("handwritten")]
        stale = [m for m in waiting if (days_since(m.get("summarized")) or 0) > stale_days]
        last = max([m.get("summarized") or "" for m in ms] or [""])
        exam = cfg["exams"].get(s["slug"])
        exam_txt = "%s (in %d days)" % (exam, -days_since(exam)) if exam else "-"
        print("  %-22s %5d %5d %5d %5d %8d %6d  %-11s %s" % (
            s["slug"], len(ms) + len(pending.get(s["slug"], [])), len(ms), sum(1 for m in ms if m.get("handwritten")),
            sum(1 for m in ms if m.get("reviewed")), len(waiting), len(stale), last or "-", exam_txt))

    n_pending = sum(len(v) for v in pending.values())
    if n_pending:
        print("\nNOT SUMMARIZED YET: %d new or changed file(s). Run /update." % n_pending)
        for slug, paths in pending.items():
            for p in paths:
                print("  [%s] %s" % (slug or "?", p))
    if res["placeholders"]:
        print("\nNOT DOWNLOADED FROM ICLOUD: %s" % "; ".join(res["placeholders"]))

    queue = handwrite_queue(cfg, tr)
    stale = [(mid, m) for mid, m in queue if (days_since(m.get("summarized")) or 0) > stale_days]
    print("\nSTALE: summarized more than %d days ago and not handwritten: %d" % (stale_days, len(stale)))
    for mid, m in stale:
        print("  [%s] %s %s  (summarized %s, %d days ago)  id %s" % (
            m["subject"], m.get("label") or "", m.get("title") or "", m["summarized"], days_since(m["summarized"]), mid))

    sheets = sum(m.get("sheets", 1) for _, m in queue)
    per_day = max(1, daily // per)
    print("\nHANDWRITE QUEUE, oldest first: %d summaries, %d sheet(s), about %d min, %d day(s) at %d min a day" % (
        len(queue), sheets, sheets * per, math.ceil(sheets / per_day) if sheets else 0, daily))
    for mid, m in queue[:a.limit]:
        print("  [%s] %s %s  (summarized %s)  id %s" % (m["subject"], m.get("label") or "", m.get("title") or "", m.get("summarized"), mid))
    if len(queue) > a.limit:
        print("  ... and %d more (use --limit to see them)" % (len(queue) - a.limit))

    weak = weak_topics(tr)
    print("\nWEAK TOPICS from quizzes: %d" % len(weak))
    for w in weak:
        print("  [%s] %s  (%d of %d right, last answer %s on %s)  id %s" % (
            w["subject"], w["topic"], w["right"], w["n"], w["last"], w["last_date"], w["material"]))

    reviews = []
    weak_ids = [w["material"] for w in weak if w["material"] in tr["materials"]]
    for mid in dict.fromkeys(weak_ids):
        reviews.append((mid, tr["materials"][mid], "weak topic"))
    due = [(mid, m) for mid, m in tr["materials"].items()
           if m.get("handwritten") and not m.get("reviewed") and mid not in weak_ids and (days_since(m["handwritten"]) or 0) >= 3]
    due.sort(key=lambda r: r[1]["handwritten"])
    reviews += [(mid, m, "handwritten %s, never reviewed" % m["handwritten"]) for mid, m in due]
    print("\nREVIEW CANDIDATES: %d" % len(reviews))
    for mid, m, why in reviews[:a.limit]:
        print("  [%s] %s %s  (%s)  id %s" % (m["subject"], m.get("label") or "", m.get("title") or "", why, mid))

    # Draft plan: take the oldest waiting summary of each subject in turn, so no subject is left behind.
    _, _, mixed, _ = draft_lists(cfg, tr)
    plan, cal = calendar_plan(cfg, tr)
    if plan:
        age = (datetime.datetime.now() - datetime.datetime.strptime(cal["checked"], "%Y-%m-%dT%H:%M")).total_seconds() / 3600
        print("\nRECOMMENDED WRITING TIMES from the Google Calendar (checked %s%s)" % (
            cal["checked"].replace("T", " "), ", older than a day: refresh it" if age > 24 else ""))
        for d in plan:
            day = datetime.date.fromisoformat(d["date"])
            parts = []
            for se in d["sessions"]:
                what = ", ".join("%s %s [%s] %s %s (%d min)" % (
                    "review" if t["kind"] == "review" else "write", "", tr["materials"][t["id"]]["subject"],
                    tr["materials"][t["id"]].get("label") or "", tr["materials"][t["id"]].get("title") or "", t["min"]) for t in se["items"])
                where = {"study": " (in your study block)", "calendar": " (in your calendar)"}.get(se["where"], "")
                if se["where"] == "calendar" and se.get("event_ok") is False:
                    where = " (in your calendar, but the event title lists other sheets)"
                parts.append("%s-%s%s: %s" % (se["start"], se["end"], where, re.sub(r"\s+", " ", what)))
            if not d["known"]:
                parts.append("no calendar data for this day")
            elif d["unplaced"]:
                parts.append("no free time for %d item(s), moved to the next day" % len(d["unplaced"]))
            if d["allday"]:
                parts.append("all day: " + ", ".join(d["allday"]))
            print("  %s: %s" % (day.strftime("%a %d %b"), "; ".join(parts) if parts else "nothing planned"))
        off = off_events(plan)
        if off:
            print("\nSTUDY HUB EVENTS THAT NO LONGER FIT THE PLAN: %d (propose the change; make it only after the student's yes. "
                  "`hub.py events` gives the new text)" % len(off))
            for d, ev in off:
                print('  %s %s-%s "%s": %s' % (datetime.date.fromisoformat(d["date"]).strftime("%a %d %b"), ev["start"], ev["end"],
                                              ev["title"], event_problem(ev)))
        new = sum(1 for d in plan for se in d["sessions"] if se["where"] == "free")
        if new:
            print("\nSESSIONS NOT IN THE CALENDAR YET: %d (you may offer to add them as events; `hub.py events` gives the text)" % new)
    print("\nDRAFT PLAN for the next 7 days (%d min a day; adjust it with judgment)" % daily)
    for d in range(7):
        day = now + datetime.timedelta(days=d)
        left, tasks = daily, []
        while mixed and (left >= per * mixed[0][1].get("sheets", 1) or not tasks):
            mid, m = mixed.pop(0)
            cost = per * m.get("sheets", 1)
            tasks.append("handwrite [%s] %s %s (%d min)" % (m["subject"], m.get("label") or "", m.get("title") or "", cost))
            left -= cost
        while reviews and left >= rev:
            mid, m, why = reviews.pop(0)
            tasks.append("review [%s] %s %s (%d min, %s)" % (m["subject"], m.get("label") or "", m.get("title") or "", rev, why))
            left -= rev
        print("  %s: %s" % (day.strftime("%a %d %b"), "; ".join(tasks) if tasks else "nothing waiting"))
    if mixed:
        print("  After these 7 days %d summaries are still waiting." % len(mixed))


def cmd_config(a):
    cfg = load_config()
    print("Settings block in CLAUDE.md is valid.")
    print("Language: default %s, written in %s" % (cfg["default_language"], " + ".join(cfg["languages"])))
    print("Study time: %d min a day, %d min per sheet, stale after %d days" % (cfg["daily_minutes"], cfg["minutes_per_summary"], cfg["stale_days"]))
    print("Exam period: %s" % (cfg["exam_period"] or "not set"))
    cal = planner.settings(cfg)
    print("Calendar: %s, calendars %s, writing window %s to %s, buffer %s min" % (
        "on" if cal.get("enabled", True) else "off", ", ".join(cal.get("calendars", [])), cal["day_start"], cal["day_end"], cal["buffer_minutes"]))
    print("Subjects:")
    for s in cfg["subjects"]:
        print("  %-20s %-45s folders: %s%s" % (s["slug"], s["name"], ", ".join(s["folders"]) or "-",
                                             "   exam: " + cfg["exams"][s["slug"]] if s["slug"] in cfg["exams"] else ""))
    print("Ignore list (%d):" % len(cfg["ignore"]))
    for p in cfg["ignore"]:
        print("  %s" % p)


def cmd_build(a):
    cfg, tr = load_config(), load_tracker()
    rebuild(cfg, tr)


def cmd_pdf(a):
    cfg, tr = load_config(), load_tracker()
    only = None
    if a.ids:
        only = []
        for w in a.ids:
            if w in [s["slug"] for s in cfg["subjects"]]:
                only += [mid for mid, m in tr["materials"].items() if m["subject"] == w] + ["master:" + w, "exam:" + w]
            else:
                only += find_ids(tr, [w]) if w in tr["materials"] or any(k.startswith(w) for k in tr["materials"]) else [w]
    rep = render_pdfs(cfg, tr, force=a.force, only=only)
    if rep is not None and not rep["jobs"]:
        print("All PDFs are up to date (use --force to render them again).")
    rebuild(cfg, tr, quiet=True)
    print("PDF library: %s" % os.path.relpath(os.path.join(HUB, "pdf"), ROOT))


def cmd_preview(a):
    """Render chosen summaries (or master:<slug> / exam:<slug>) into cache.nosync/preview/ to look at the layout.
    The PDF library, its index and the tracker stay untouched."""
    cfg, tr = load_config(), load_tracker()
    out_dir = os.path.join(CACHE, "preview")
    langs = [a.lang] if a.lang else cfg["languages"]
    jobs = []
    for w in a.ids:
        if ":" in w and w.split(":")[0] in ("master", "exam"):
            which, slug = w.split(":", 1)
            for lang in langs:
                page, _ = render.subject_doc(HUB, cfg, slug, which, lang)
                if page:
                    jobs.append((page, os.path.join(out_dir, "%s-%s%s.pdf" % (which, slug, "" if lang == "en" else ".de"))))
            continue
        for mid in find_ids(tr, [w]):
            for lang in langs:
                page, _ = render.summary_doc(HUB, cfg, tr["materials"][mid], lang)
                if page:
                    jobs.append((page, os.path.join(out_dir, "%s%s.pdf" % (mid.replace("/", "__"), "" if lang == "en" else ".de"))))
    if not jobs:
        die("Nothing to preview. Give summary ids (see `hub.py list`) or master:<slug>.")
    res = render.print_pdfs(HUB, jobs)
    for path, info in sorted(res.items()):
        print("%s  (%s pages, paper version %s)" % (os.path.relpath(path, ROOT), (info or {}).get("pages", "?"), (info or {}).get("a_pages", "?")))


def cmd_calendar(a):
    cfg, tr = load_config(), load_tracker()
    if a.clear:
        try:
            os.remove(os.path.join(HUB, "calendar.json"))
        except OSError:
            pass
        print("Calendar data removed.")
        rebuild(cfg, tr)
        return
    payloads = []
    for path in a.events or []:
        try:
            with open(path, encoding="utf-8") as f:
                payloads.append(json.load(f))
        except (OSError, ValueError) as e:
            die("Could not read %s: %s" % (path, e))
    for text in a.json or []:
        try:
            payloads.append(json.loads(text))
        except ValueError as e:
            die("--json is not valid JSON: %s" % e)
    if not payloads:
        die("Give the list_events results with --events <file> (or --json '<json>').")
    cal = planner.import_events(cfg, payloads)
    planner.save(HUB, cal)
    busy = sum(len(d["busy"]) for d in cal["days"].values())
    study = sum(len(d["study"]) for d in cal["days"].values())
    print("Calendar saved: %s to %s, %d busy blocks, %d study blocks (only times of his events are stored, no titles)." % (
        cal["from"], cal["to"], busy, study))
    hub_ev = sum(len(d.get("hub", [])) for d in cal["days"].values())
    if hub_ev:
        print("Study Hub events found: %d (kept with time, id and title, to check them against the plan)." % hub_ev)
    plan, _ = calendar_plan(cfg, tr)
    for d in plan or []:
        day = datetime.date.fromisoformat(d["date"])
        line = ", ".join("%s-%s %s%s" % (se["start"], se["end"], " + ".join(
            (tr["materials"][t["id"]].get("label") or t["id"]) + ("" if t["kind"] == "write" else " (review)") for t in se["items"]),
            {"calendar": " (Study Hub event)" if se.get("event_ok") is not False else " (Study Hub event, title out of date)",
             "study": " (in a study block)"}.get(se["where"], ""))
            for se in d["sessions"])
        print("  %s: %s" % (day.strftime("%a %d %b"), line or ("no free time" if d["known"] else "no data")))
    off = off_events(plan)
    if off:
        print("Study Hub events that no longer fit the plan: %d (see `hub.py events`; change them only after his yes)." % len(off))
    rebuild(cfg, tr)


def cmd_events(a):
    """The hub's own calendar events compared with the plan, with the exact text for every proposed change."""
    cfg, tr = load_config(), load_tracker()
    plan, cal = calendar_plan(cfg, tr)
    if not plan:
        die("No calendar data yet. Refresh the calendar first (see CLAUDE.md, Recommended writing times).")
    print("Study Hub events in his main calendar, compared with the plan (calendar checked %s, times %s)." % (
        cal["checked"].replace("T", " "), planner.settings(cfg)["timezone"]))
    print("Propose these to the student. Create, change or delete an event only after his yes, then refresh the calendar.\n")

    def show(label, text):
        print("         %s" % label)
        for line in text.split("\n"):
            print("         | %s" % line)

    n = 0
    for d in plan:
        day = datetime.date.fromisoformat(d["date"]).strftime("%a %d %b")
        for ev in d.get("events", []):
            st = ev.get("state")
            if st is None:
                continue
            n += 1
            if st == "ok":
                print("OK       %s %s-%s  %s" % (day, ev["start"], ev["end"], ev["title"]))
            elif st == "update":
                title, desc = hub_event_text(cfg, tr, ev["items"])
                print("UPDATE   %s %s-%s  event id %s" % (day, ev["start"], ev["end"], ev["id"]))
                print("         title now: %s" % ev["title"])
                print("         new title: %s" % title)
                show("new description:", desc)
            else:
                print("%s %s %s-%s  event id %s  \"%s\": %s" % ("DELETE? " if st == "empty" else "CLASH   ", day, ev["start"], ev["end"],
                                                              ev["id"], ev["title"], event_problem(ev)))
        for se in d["sessions"]:
            if se["where"] != "free":
                continue
            n += 1
            title, desc = hub_event_text(cfg, tr, se["items"])
            print("NEW      %s %s-%s  start %sT%s:00  end %sT%s:00" % (day, se["start"], se["end"], d["date"], se["start"], d["date"], se["end"]))
            print("         title: %s" % title)
            show("description:", desc)
    if not n:
        print("No Study Hub events in the next 7 days and no free sessions to add.")


# ---------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser(description="Study Hub", formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    sub = ap.add_subparsers(dest="command")
    sub.required = True

    p = sub.add_parser("scan")
    p.add_argument("--dry-run", action="store_true", help="only report, change nothing")
    p.set_defaults(fn=cmd_scan)

    p = sub.add_parser("info")
    p.add_argument("file")
    p.set_defaults(fn=cmd_info)

    p = sub.add_parser("text")
    p.add_argument("file")
    p.add_argument("--pages", help="for example 1-20 (pages, slides or sheets)")
    p.set_defaults(fn=cmd_text)

    p = sub.add_parser("chunks")
    p.add_argument("file")
    p.add_argument("--pages", help="for example 1-40; default is the whole file")
    p.add_argument("--size", type=int, default=10, help="pages per chunk (the Read tool takes at most 10)")
    p.set_defaults(fn=cmd_chunks)

    p = sub.add_parser("media")
    p.add_argument("file")
    p.set_defaults(fn=cmd_media)

    p = sub.add_parser("image")
    p.add_argument("file")
    p.set_defaults(fn=cmd_image)

    p = sub.add_parser("diff")
    p.add_argument("file")
    p.set_defaults(fn=cmd_diff)

    p = sub.add_parser("lint")
    p.add_argument("summary", nargs="+")
    p.add_argument("--sheets", type=int, default=1, choices=(1, 2))
    p.add_argument("--exam", action="store_true", help="check an EXAM.md (max 3 pages)")
    p.set_defaults(fn=cmd_lint)

    p = sub.add_parser("register")
    p.add_argument("--summary", required=True, help="subjects/<subject>/summaries/<name>.md (the English file)")
    p.add_argument("--source", required=True, action="append",
                   help="original file; repeat for several. 'file.pdf::27-34' = only these pages of that file")
    p.add_argument("--kind", required=True, choices=KINDS)
    p.add_argument("--label", required=True, help="short label, for example L3 or Ex 2")
    p.add_argument("--order", required=True, type=float, help="position inside the subject, for example 3 or 3.5")
    p.add_argument("--title", required=True)
    p.add_argument("--title-de", dest="title_de", help="German title for the dashboard")
    p.add_argument("--date", help="lecture date YYYY-MM-DD if known, else the file date")
    p.add_argument("--pages", help="pages of the source this summary covers, for example 1-24")
    p.add_argument("--sheets", type=int, default=1, choices=(1, 2), help="handwritten A4 pages (2 only if truly needed)")
    p.add_argument("--note", help="for a changed file: what is new compared with the old version")
    p.add_argument("--keep-status", action="store_true", help="changed file, but the change does not affect the paper version")
    p.add_argument("--force", action="store_true", help="register even though the format check failed")
    p.set_defaults(fn=cmd_register)

    p = sub.add_parser("skip")
    p.add_argument("path", nargs="+")
    p.add_argument("--reason", required=True, choices=("not-study", "locked", "unreadable", "other"))
    p.add_argument("--note")
    p.set_defaults(fn=cmd_skip)

    p = sub.add_parser("mark")
    p.add_argument("status", choices=("handwritten", "reviewed", "summarized"))
    p.add_argument("ids", nargs="*", help="summary ids, or unique beginnings of ids")
    p.add_argument("--subject", help="mark every summary of this subject")
    p.add_argument("--only", choices=("summarized", "handwritten", "reviewed"), help="with --subject: only those in this state")
    p.add_argument("--date", help="YYYY-MM-DD, default today")
    p.set_defaults(fn=cmd_mark)

    p = sub.add_parser("list")
    p.add_argument("--subject")
    p.add_argument("--status", choices=("summarized", "handwritten", "reviewed"))
    p.add_argument("--sources", action="store_true", help="also show the original files")
    p.set_defaults(fn=cmd_list)

    p = sub.add_parser("status")
    p.add_argument("--limit", type=int, default=15)
    p.set_defaults(fn=cmd_status)

    p = sub.add_parser("quiz-log")
    p.add_argument("--material", required=True, help="summary id the question came from")
    p.add_argument("--topic", required=True, help="short topic name, reuse the same wording for the same topic")
    p.add_argument("--result", required=True, choices=("correct", "partial", "wrong"))
    p.set_defaults(fn=cmd_quiz_log)

    p = sub.add_parser("pdf")
    p.add_argument("ids", nargs="*", help="summary ids, subject slugs, master:<slug> or exam:<slug>; default: everything that changed")
    p.add_argument("--force", action="store_true", help="render again even if nothing changed")
    p.set_defaults(fn=cmd_pdf)

    p = sub.add_parser("calendar")
    p.add_argument("--events", action="append", help="a JSON file with a list_events result (repeat for several calendars)")
    p.add_argument("--json", action="append", help="a list_events result as JSON text")
    p.add_argument("--clear", action="store_true", help="forget the calendar data")
    p.set_defaults(fn=cmd_calendar)

    p = sub.add_parser("events")
    p.set_defaults(fn=cmd_events)

    p = sub.add_parser("preview")
    p.add_argument("ids", nargs="+", help="summary ids (or unique beginnings), master:<slug>, exam:<slug>")
    p.add_argument("--lang", choices=["en", "de"], help="only this language")
    p.set_defaults(fn=cmd_preview)

    for name, fn in (("config", cmd_config), ("build", cmd_build), ("clean", cmd_clean)):
        p = sub.add_parser(name)
        p.set_defaults(fn=fn)

    a = ap.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
