#!/usr/bin/env python3
"""Study Hub: build the offline dashboard (_study-hub/Study Hub.html).

One self-contained HTML file: no internet, no server. Everything it shows is
read from tracker.json and the Markdown files in subjects/.
Run it through `hub.py build` (hub.py also runs it after every change).

It must sit at the top of _study-hub/: Safari lets a local page open only files in
its own folder and below (pdf/...). Links that go up (../) fail there, and one that
opens a new tab even crashes the page. So the originals in the University folder are
shown as paths, not links.
"""
import datetime
import html
import json
import os
import re
from urllib.parse import quote

PART_A_RE = re.compile(r"^#\s+(?:PART|TEIL)\s+A\b[^\n]*$", re.M | re.I)
PART_B_RE = re.compile(r"^#\s+(?:PART|TEIL)\s+B\b[^\n]*$", re.M | re.I)


def split_parts(md):
    """Return (part_a, part_b). Either is None when its heading is missing."""
    a = PART_A_RE.search(md)
    b = PART_B_RE.search(md)
    part_a = md[a.end():(b.start() if b and b.start() > a.end() else len(md))].strip() if a else None
    part_b = md[b.end():].strip() if b else None
    return part_a, part_b


# ---------------------------------------------------------------- Markdown -> HTML (small subset)

LIST_RE = re.compile(r"^(\s*)([-*+]|\d+[.)])\s+(.*)$")
HEAD_RE = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
HR_RE = re.compile(r"^\s*([-*_])(?:\s*\1){2,}\s*$")
DASHBOARD_FILE = "Study Hub.html"  # at the top of _study-hub, see the module docstring
COLOR_RE = re.compile(r"\{(blue|orange|green|red|brown|gray|mark):([^{}]+)\}")
SUB_RE = re.compile(r"(?<=\S)~([^\s~*=]{1,14})~")
SUP_RE = re.compile(r"(?<=\S)\^([^\s^*=]{1,10})\^")
TOL_RE = re.compile(r"\{tol:([^{}/]+)/([^{}/]+)\}")  # {tol:+0.3/-0.1} = stacked deviations, {tol:H7/k6} = stacked fit
TABLE_SEP_RE = re.compile(r"^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$")


def inline(text):
    text = html.escape(text, quote=False).replace("\\|", "|")  # \| = a literal bar (needed inside tables)
    codes = []

    def stash(m):
        codes.append(m.group(1))
        return "\x00%d\x00" % (len(codes) - 1)

    def link(m):
        url = m.group(2)
        if not re.match(r"^\s*(https?:|mailto:)", url, re.I):
            return m.group(1)  # only web links: a local file link would fail (or crash the page) in Safari
        return '<a href="%s" target="_blank" rel="noopener">%s</a>' % (url.replace('"', "%22"), m.group(1))

    text = re.sub(r"`([^`]+)`", stash, text)
    # study-sheet markers: {blue:text} colours (blue, orange, green, red, brown, gray, mark), G~UB~ subscript, x^2^ superscript
    text = TOL_RE.sub(lambda m: '<span class="tol"><span>%s</span><span>%s</span></span>' % (m.group(1).strip(), m.group(2).strip()), text)
    text = COLOR_RE.sub(lambda m: '<span class="c-%s">%s</span>' % (m.group(1), m.group(2)), text)
    text = SUB_RE.sub(r"<sub>\1</sub>", text)
    text = SUP_RE.sub(r"<sup>\1</sup>", text)
    text = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", link, text)
    text = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"(?<![\w*])\*(?!\s)([^*]+?)(?<!\s)\*(?![\w*])", r"<em>\1</em>", text)
    text = re.sub(r"(?<![\w_])_(?!\s)([^_]+?)(?<!\s)_(?![\w_])", r"<em>\1</em>", text)
    text = re.sub(r"\x00(\d+)\x00", lambda m: "<code>%s</code>" % codes[int(m.group(1))], text)
    return text


def _cells(line):
    line = line.strip()
    if line.startswith("|"):
        line = line[1:]
    if line.endswith("|"):
        line = line[:-1]
    return [c.strip() for c in line.split("|")]


def _list(lines, i):
    items = []
    while i < len(lines):
        m = LIST_RE.match(lines[i])
        if m:
            items.append([len(m.group(1).expandtabs(4)), m.group(2)[0].isdigit(), m.group(3)])
            i += 1
        elif items and lines[i].strip() and lines[i][:1] in (" ", "\t"):
            items[-1][2] += "\n" + lines[i].strip()
            i += 1
        else:
            break
    out, stack = [], []
    for indent, ordered, text in items:
        tag = "ol" if ordered else "ul"
        while stack and indent < stack[-1][0]:
            out.append("</li></%s>" % stack.pop()[1])
        if stack and indent == stack[-1][0]:
            if stack[-1][1] != tag:
                out.append("</li></%s><%s>" % (stack.pop()[1], tag))
                stack.append((indent, tag))
            else:
                out.append("</li>")
        else:
            out.append("<%s>" % tag)
            stack.append((indent, tag))
        out.append("<li>" + inline(text).replace("\n", "<br>"))
    while stack:
        out.append("</li></%s>" % stack.pop()[1])
    return "".join(out), i


def md_to_html(md):
    lines = (md or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    out, i, n = [], 0, len(lines)
    while i < n:
        line = lines[i]
        stripped = line.strip()
        if not stripped or stripped.startswith(":::") or re.match(r"^\{\{fig:[\w.-]+\}\}$", stripped):
            i += 1  # column markers and figure places only matter in the PDF
            continue
        if stripped.startswith("```"):
            block = []
            i += 1
            while i < n and not lines[i].strip().startswith("```"):
                block.append(lines[i])
                i += 1
            i += 1
            out.append("<pre><code>%s</code></pre>" % html.escape("\n".join(block), quote=False))
            continue
        m = HEAD_RE.match(line)
        if m:
            level = len(m.group(1))
            out.append("<h%d>%s</h%d>" % (level, inline(m.group(2)), level))
            i += 1
            continue
        if HR_RE.match(line):
            out.append("<hr>")
            i += 1
            continue
        if "|" in line and i + 1 < n and TABLE_SEP_RE.match(lines[i + 1]) and "-" in lines[i + 1]:
            head = _cells(line)
            i += 2
            rows = []
            while i < n and "|" in lines[i] and lines[i].strip():
                rows.append(_cells(lines[i]))
                i += 1
            t = ["<table><thead><tr>"]
            t += ["<th>%s</th>" % inline(c) for c in head]
            t.append("</tr></thead><tbody>")
            for row in rows:
                row = (row + [""] * len(head))[:max(len(head), 1)]
                t.append("<tr>%s</tr>" % "".join("<td>%s</td>" % inline(c) for c in row))
            t.append("</tbody></table>")
            out.append("".join(t))
            continue
        if stripped.startswith(">"):
            block = []
            while i < n and lines[i].strip().startswith(">"):
                block.append(re.sub(r"^\s*>\s?", "", lines[i]))
                i += 1
            m2 = re.match(r"^\s*\[!(\w+)\]\s*(.*)$", block[0]) if block else None
            if m2:  # callout of the study sheet: "> [!trap] Table traps"
                block[0] = ("**%s**" % m2.group(2)) if m2.group(2) else ""
            out.append("<blockquote>%s</blockquote>" % md_to_html("\n".join(block)))
            continue
        if LIST_RE.match(line):
            block, i = _list(lines, i)
            out.append(block)
            continue
        para = []
        while i < n and lines[i].strip():
            s = lines[i]
            if para and (HEAD_RE.match(s) or LIST_RE.match(s) or s.strip().startswith(("```", ">")) or HR_RE.match(s)):
                break
            para.append(s.strip())
            i += 1
        out.append("<p>%s</p>" % "<br>".join(inline(p) for p in para))
    return "\n".join(out)


# ---------------------------------------------------------------- data for the page

def _read(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except OSError:
        return None


def _both(hub, rel):
    """{lang: markdown} for a file and its .de twin."""
    base, ext = os.path.splitext(rel)
    out = {}
    for lang, r in (("en", rel), ("de", base + ".de" + ext)):
        md = _read(os.path.join(hub, r))
        if md is not None and md.strip():
            out[lang] = md
    return out


def _pdf(extra, key):
    """{lang: {"href", "pages", "name"}} for one entry of the PDF manifest."""
    out = {}
    for lang, e in ((extra or {}).get("pdf") or {}).get(key, {}).items():
        if e.get("path") and os.path.exists(os.path.join(extra["hub"], e["path"])):
            out[lang] = {"href": quote(e["path"], safe="/"), "pages": e.get("pages"), "name": os.path.basename(e["path"])}
    return out or None


def collect(hub, cfg, tr, pending, weak, today, extra=None):
    extra = dict(extra or {}, hub=hub)
    try:
        import render
        colours = {s["slug"]: render.colours(cfg, s["slug"])[0] for s in cfg["subjects"]}
    except Exception:
        colours = {}
    subjects = []
    for s in cfg["subjects"]:
        folder = "subjects/%s" % s["slug"]
        master = {lang: md_to_html(md) for lang, md in _both(hub, folder + "/MASTER.md").items()}
        exam = {}
        for lang, md in _both(hub, folder + "/EXAM.md").items():
            a, b = split_parts(md)
            exam[lang] = {"a": md_to_html(a if a is not None else md), "b": md_to_html(b or "")}
        subjects.append({
            "slug": s["slug"], "name": s["name"], "short": s.get("short") or s["name"],
            "exam_date": (cfg.get("exams") or {}).get(s["slug"]),
            "master": master, "exam": exam,
            "pending": pending.get(s["slug"], []),
            "color": colours.get(s["slug"], "#2d6a66"),
            "pdf_master": _pdf(extra, "master:" + s["slug"]), "pdf_exam": _pdf(extra, "exam:" + s["slug"]),
            "pdf_all": _pdf(extra, "all:" + s["slug"]),
        })
    order = {s["slug"]: i for i, s in enumerate(cfg["subjects"])}
    materials = []
    for mid, m in tr["materials"].items():
        a, b = {}, {}
        for lang, md in _both(hub, m["summary"]).items():
            pa, pb = split_parts(md)
            a[lang] = md_to_html(pa if pa is not None else md)
            b[lang] = md_to_html(pb or "")
        materials.append({
            "id": mid, "subject": m["subject"], "kind": m.get("kind"), "label": m.get("label") or "",
            "title": m.get("title") or mid, "title_de": m.get("title_de"), "order": m.get("order", 0),
            "date": m.get("date"), "pages": m.get("pages"), "sheets": m.get("sheets", 1),
            "status": m.get("status"), "summarized": m.get("summarized"),
            "handwritten": m.get("handwritten"), "reviewed": m.get("reviewed"),
            "update_note": m.get("update_note"), "prev_handwritten": m.get("prev_handwritten"),
            "summary": m["summary"],
            "sources": [{"name": os.path.basename(s["path"]), "path": s["path"], "pages": s.get("pages")} for s in m["sources"]],
            "a": a, "b": b,
            "pdf": _pdf(extra, mid),
        })
    materials.sort(key=lambda m: (order.get(m["subject"], 999), m["order"], m["label"], m["id"]))
    unreadable = [{"path": p, "reason": s.get("reason"), "note": s.get("note", "")}
                  for p, s in sorted(tr.get("skipped", {}).items())
                  if s.get("reason") in ("locked", "unsupported", "unreadable")]
    return {
        "built": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
        "settings": {
            "default_language": cfg.get("default_language", "en"),
            "daily_minutes": cfg.get("daily_minutes", 60),
            "minutes_per_summary": cfg.get("minutes_per_summary", 25),
            "stale_days": cfg.get("stale_days", 5),
            "exam_period": cfg.get("exam_period"),
        },
        "subjects": subjects, "materials": materials,
        "unreadable": unreadable, "weak": weak,
        "pending_unmapped": pending.get(None, []) or pending.get("?", []),
        "plan": extra.get("plan") or [], "calendar": extra.get("calendar"),
    }


def build(hub, cfg, tr, pending, weak, today, extra=None):
    data = collect(hub, cfg, tr, pending, weak, today, extra)
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    page = TEMPLATE.replace("__DATA__", payload)
    out = os.path.join(hub, DASHBOARD_FILE)
    tmp = out + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(page)
    os.replace(tmp, out)
    # the old place (dashboard/index.html, until 25 Nov 2026) could not open the PDFs in Safari
    old = os.path.join(hub, "dashboard")
    for name in ("index.html", "index.html.tmp"):
        try:
            os.remove(os.path.join(old, name))
        except OSError:
            pass
    try:
        os.rmdir(old)
    except OSError:
        pass
    return out


# ---------------------------------------------------------------- the page

TEMPLATE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Study Hub</title>
<style>
:root {
  --bg: #f5f3ee; --surface: #fffefb; --ink: #23282d; --muted: #686d74; --line: #e3ded4; --tint: #efece5;
  --accent: #2d6a66; --accent-soft: #dfeceb; --warn: #9a5208; --warn-soft: #fbf0df; --ok: #33744d; --ok-soft: #e2f0e7;
  --bar1: #b4ccc9; --bar2: #2d6a66; --bar3: #33744d; --mark: #fff0a8;
  --shadow: 0 1px 2px rgba(40,35,25,.05), 0 6px 20px rgba(40,35,25,.04);
  --sans: -apple-system, BlinkMacSystemFont, "Segoe UI", system-ui, sans-serif;
  --serif: Charter, "Iowan Old Style", "Palatino Linotype", Georgia, serif;
  --mono: ui-monospace, "SF Mono", Menlo, Consolas, monospace;
}
@media (prefers-color-scheme: dark) {
  :root {
    --bg: #15181b; --surface: #1d2125; --ink: #e8e5de; --muted: #9a9fa6; --line: #2e343a; --tint: #24292e;
    --accent: #7fc5bd; --accent-soft: #20332f; --warn: #e3aa60; --warn-soft: #362b1a; --ok: #84c99d; --ok-soft: #1e3126;
    --bar1: #3a5350; --bar2: #7fc5bd; --bar3: #84c99d; --mark: #6b5a12; --shadow: none;
  }
}
* { box-sizing: border-box; }
html { -webkit-text-size-adjust: 100%; }
body { margin: 0; background: var(--bg); color: var(--ink); font: 16px/1.55 var(--sans); }
a { color: var(--accent); text-decoration: none; }
a:hover { text-decoration: underline; }
button { font: inherit; color: inherit; cursor: pointer; }
h1, h2, h3 { line-height: 1.25; margin: 0; text-wrap: balance; }
.wrap { max-width: 1040px; margin: 0 auto; padding: 0 20px; }

.top { position: sticky; top: 0; z-index: 5; background: var(--bg); border-bottom: 1px solid var(--line); }
.top .wrap { display: flex; align-items: center; gap: 16px; height: 60px; }
.brand { font-weight: 650; font-size: 17px; color: var(--ink); letter-spacing: -.01em; white-space: nowrap; }
.brand:hover { text-decoration: none; }
.search { flex: 1; display: flex; justify-content: center; }
.search input { width: 100%; max-width: 440px; height: 38px; padding: 0 14px; border: 1px solid var(--line);
  border-radius: 10px; background: var(--surface); color: var(--ink); font: inherit; font-size: 15px; }
.search input:focus, button:focus-visible, a:focus-visible, summary:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
.lang { display: flex; border: 1px solid var(--line); border-radius: 10px; overflow: hidden; background: var(--surface); }
.lang button { border: 0; background: none; padding: 7px 12px; font-size: 13px; font-weight: 600; color: var(--muted); }
.lang button[aria-pressed="true"] { background: var(--accent); color: var(--surface); }

main { padding: 32px 0 64px; min-height: 70vh; }
.eyebrow { margin: 0 0 6px; font-size: 13px; letter-spacing: .06em; text-transform: uppercase; color: var(--muted); }
.hero h1 { font-size: 30px; letter-spacing: -.02em; }
.hero .sub { margin: 8px 0 0; color: var(--muted); max-width: 62ch; }
.section { margin-top: 40px; }
.section > h2 { font-size: 19px; letter-spacing: -.01em; }
.section > .hint { margin: 2px 0 14px; color: var(--muted); font-size: 14px; }
.card { background: var(--surface); border: 1px solid var(--line); border-radius: 14px; box-shadow: var(--shadow); }

.next { list-style: none; margin: 0; padding: 4px 0; }
.next li + li { border-top: 1px solid var(--line); }
.next a { display: grid; grid-template-columns: 28px minmax(0, 1fr) auto; gap: 12px; align-items: center; padding: 12px 18px; color: var(--ink); }
.next a:hover { background: var(--tint); text-decoration: none; }
.next .n { color: var(--muted); font-variant-numeric: tabular-nums; font-size: 14px; }
.next .what { min-width: 0; }
.next .what b { font-weight: 600; }
.next .subj { display: block; font-size: 13px; color: var(--muted); }
.next .age { font-size: 13px; color: var(--muted); white-space: nowrap; }
.next .age.late { color: var(--warn); font-weight: 600; }
.more { display: block; width: 100%; border: 0; border-top: 1px solid var(--line); background: none; padding: 11px; font-size: 14px; color: var(--accent); border-radius: 0 0 14px 14px; }
.more:hover { background: var(--tint); }
.empty { padding: 18px; color: var(--muted); }

.navlink { font-weight: 600; font-size: 14px; color: var(--muted); padding: 6px 10px; border-radius: 8px; white-space: nowrap; }
.navlink:hover, .navlink.on { background: var(--tint); color: var(--ink); text-decoration: none; }
.acts { display: flex; gap: 8px; flex-wrap: wrap; align-items: flex-start; justify-content: flex-end; }
.pdfwrap { margin: 14px 0 2px; border: 1px solid var(--line); border-radius: 12px; overflow: hidden; background: #3c4046; }
iframe.pdf { width: 100%; height: 84vh; border: 0; display: block; background: #3c4046; }
.chip.plan { background: var(--accent-soft); color: var(--accent); }
.days { list-style: none; margin: 0; padding: 4px 0; }
.days > li { display: grid; grid-template-columns: 132px minmax(0, 1fr); gap: 14px; padding: 12px 18px; }
.days > li + li { border-top: 1px solid var(--line); }
.days .d { font-weight: 650; }
.days .d small { display: block; font-weight: 400; color: var(--muted); font-size: 12px; }
.sess { margin: 0 0 5px; line-height: 1.45; }
.sess:last-child { margin-bottom: 0; }
.sess .tm { font-variant-numeric: tabular-nums; font-weight: 700; color: var(--accent); margin-right: 8px; white-space: nowrap; }
.sess .where, .days .none { font-size: 13px; color: var(--muted); }
.lib-controls { display: flex; flex-wrap: wrap; gap: 10px 18px; align-items: center; margin: 4px 0 20px; }
.lib-controls label { font-size: 13px; color: var(--muted); display: flex; gap: 6px; align-items: center; }
.lib-controls select { font: inherit; font-size: 14px; color: var(--ink); background: var(--surface); border: 1px solid var(--line); border-radius: 8px; padding: 6px 8px; }
.lgroup { margin-bottom: 26px; }
.lgroup > h3 { font-size: 15px; margin: 0 0 8px; display: flex; align-items: center; gap: 8px; }
.lgroup > h3 .sw { width: 12px; height: 12px; border-radius: 3px; display: inline-block; }
.lgroup > h3 .cnt { color: var(--muted); font-weight: 400; font-size: 13px; }
.lrow { display: grid; grid-template-columns: 5px minmax(0, 1fr) auto; gap: 14px; align-items: center; padding: 10px 16px 10px 12px; }
.lrow + .lrow { border-top: 1px solid var(--line); }
.lrow .bar { width: 5px; align-self: stretch; border-radius: 3px; }
.lrow .main { min-width: 0; }
.lrow .main a { color: var(--ink); font-weight: 600; }
.lrow .meta2 { font-size: 12.5px; color: var(--muted); display: flex; gap: 10px; flex-wrap: wrap; margin-top: 2px; align-items: center; }
.lrow .acts .btn { padding: 5px 11px; font-size: 13px; }
.lrow.doc .main a { font-weight: 650; }
.grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(300px, 1fr)); gap: 16px; }
.subject { display: block; padding: 18px 18px 16px; color: var(--ink); }
.subject:hover { text-decoration: none; border-color: var(--accent); }
.subject h3 { font-size: 17px; }
.subject .count { margin: 2px 0 14px; font-size: 13px; color: var(--muted); }
.bars { display: grid; gap: 8px; }
.bar { display: grid; grid-template-columns: 96px minmax(0, 1fr) 46px; gap: 10px; align-items: center; font-size: 13px; color: var(--muted); }
.bar .track { height: 8px; border-radius: 4px; background: var(--tint); overflow: hidden; }
.bar .fill { display: block; height: 100%; border-radius: 4px; }
.bar.b1 .fill { background: var(--bar1); } .bar.b2 .fill { background: var(--bar2); } .bar.b3 .fill { background: var(--bar3); }
.bar .num { text-align: right; font-variant-numeric: tabular-nums; }
.flag { margin-top: 14px; padding: 8px 10px; border-radius: 8px; font-size: 13px; line-height: 1.4; }
.flag.behind { background: var(--warn-soft); color: var(--warn); font-weight: 600; }
.flag.pending { background: var(--tint); color: var(--ink); }
.flag.fine { background: var(--ok-soft); color: var(--ok); }
.subject .last { margin-top: 10px; font-size: 13px; color: var(--muted); }

.crumb { font-size: 14px; }
.subject-head h1 { font-size: 28px; letter-spacing: -.02em; margin-top: 8px; }
.subject-head .meta { margin: 6px 0 0; color: var(--muted); font-size: 14px; }
.actions { display: flex; flex-wrap: wrap; gap: 10px; margin-top: 16px; }
.btn { border: 1px solid var(--line); background: var(--surface); border-radius: 10px; padding: 8px 14px; font-size: 14px; color: var(--ink); display: inline-block; }
.btn:hover { border-color: var(--accent); text-decoration: none; }
.btn.primary { background: var(--accent); border-color: var(--accent); color: var(--surface); }
.subject-bars { max-width: 460px; margin-top: 18px; }
.notice { margin-top: 18px; padding: 12px 14px; border-radius: 10px; font-size: 14px; }
.notice.warn { background: var(--warn-soft); color: var(--warn); }
.notice.plain { background: var(--tint); }
.notice ul { margin: 6px 0 0; padding-left: 20px; }

details.fold > summary { cursor: pointer; padding: 14px 18px; font-weight: 600; list-style: none; display: flex; align-items: center; gap: 10px; }
details.fold > summary::-webkit-details-marker { display: none; }
details.fold > summary::before { content: ""; width: 7px; height: 7px; border-right: 2px solid var(--muted); border-bottom: 2px solid var(--muted); transform: rotate(-45deg); transition: transform .15s; flex: none; }
details.fold[open] > summary::before { transform: rotate(45deg); }
details.fold > .md { padding: 4px 22px 20px; border-top: 1px solid var(--line); }

.toc { display: flex; flex-wrap: wrap; gap: 8px; margin: 12px 0 0; }
.toc a { font-size: 13px; padding: 4px 10px; border: 1px solid var(--line); border-radius: 999px; background: var(--surface); color: var(--ink); }
.toc a.done { color: var(--ok); border-color: var(--ok-soft); background: var(--ok-soft); }

.sheet { margin-top: 22px; overflow: hidden; scroll-margin-top: 76px; }
.sheet-head { padding: 16px 20px 14px; display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 8px 16px; align-items: start; }
.sheet-head h3 { font-size: 18px; }
.sheet-head h3 a { color: var(--ink); }
.sheet-head .tags { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin-bottom: 6px; font-size: 13px; color: var(--muted); }
.label { font-weight: 700; color: var(--accent); letter-spacing: .02em; }
.chip { padding: 2px 9px; border-radius: 999px; font-size: 12px; font-weight: 600; }
.chip.summarized { background: var(--tint); color: var(--ink); }
.chip.handwritten { background: var(--accent-soft); color: var(--accent); }
.chip.reviewed { background: var(--ok-soft); color: var(--ok); }
.chip.late { background: var(--warn-soft); color: var(--warn); }
.sources { margin-top: 6px; font-size: 13px; color: var(--muted); overflow-wrap: anywhere; }
.sources a + a::before, .sources .src + .src::before { content: " \00b7 "; color: var(--muted); }
.sources .src { color: var(--ink); }
.changed { margin: 0 20px 14px; padding: 10px 12px; border-radius: 8px; background: var(--warn-soft); color: var(--warn); font-size: 14px; }
.band { padding: 7px 20px; font-size: 12px; letter-spacing: .06em; text-transform: uppercase; color: var(--muted); background: var(--tint); border-top: 1px solid var(--line); border-bottom: 1px solid var(--line); }
.paper { padding: 22px 28px 26px; max-width: 760px; }
.sheet details.fold { border-top: 1px solid var(--line); }
.sheet details.fold > summary { font-weight: 500; font-size: 14px; color: var(--muted); padding: 12px 20px; }
.sheet details.fold > .md { padding: 6px 28px 22px; }
.fallback { margin: 0 0 12px; font-size: 13px; color: var(--muted); font-style: italic; }

.md { overflow-wrap: break-word; }
.md > :first-child { margin-top: 0; } .md > :last-child { margin-bottom: 0; }
.md h1 { font-size: 22px; margin: 26px 0 10px; }
.md h2 { font-size: 18px; margin: 24px 0 8px; }
.md h3 { font-size: 16px; margin: 18px 0 6px; }
.md h4 { font-size: 15px; margin: 14px 0 4px; }
.md p { margin: 10px 0; }
.md ul, .md ol { margin: 8px 0; padding-left: 22px; }
.md li { margin: 3px 0; }
.md li > ul, .md li > ol { margin: 3px 0; }
.md code { font-family: var(--mono); font-size: .9em; background: var(--tint); padding: 1px 5px; border-radius: 4px; }
.md pre { margin: 12px 0; padding: 12px 14px; background: var(--tint); border-radius: 8px; overflow-x: auto; font: 14px/1.5 var(--mono); }
.md pre code { background: none; padding: 0; font-size: inherit; }
.md table { border-collapse: collapse; margin: 12px 0; font-size: .95em; display: block; overflow-x: auto; max-width: 100%; }
.md th, .md td { border: 1px solid var(--line); padding: 6px 10px; text-align: left; vertical-align: top; }
.md th { background: var(--tint); font-weight: 600; }
.md blockquote { margin: 12px 0; padding: 2px 14px; border-left: 3px solid var(--line); color: var(--muted); }
.md sub, .md sup { font-size: .72em; line-height: 0; }
.tol { display: inline-flex; flex-direction: column; vertical-align: middle; font-size: .7em; line-height: 1.05; margin-left: .15em; }
.c-blue { color: #3b6fd8; font-weight: 600; } .c-orange { color: #d0612a; font-weight: 600; } .c-green { color: #2f8f55; font-weight: 600; }
.c-red { color: #c93b3b; font-weight: 600; } .c-brown { color: #a2632a; font-weight: 600; } .c-gray { color: var(--muted); }
.c-mark { background: var(--mark); border-radius: 3px; padding: 0 2px; }
.md hr { border: 0; border-top: 1px solid var(--line); margin: 20px 0; }
.paper.md { font-family: var(--serif); font-size: 17px; line-height: 1.6; }
.paper.md > p:first-child:not(.fallback), .paper.md > p.fallback + p { margin: 0 0 14px; padding-bottom: 10px; border-bottom: 2px solid var(--ink); font-size: 18px; }
.paper.md h2 { font-family: var(--sans); font-size: 12.5px; letter-spacing: .08em; text-transform: uppercase; color: var(--accent); margin: 20px 0 6px; }
.paper.md h3 { font-size: 16px; }
mark { background: var(--mark); color: inherit; padding: 0 2px; border-radius: 2px; }

.results { list-style: none; margin: 14px 0 0; padding: 4px 0; }
.results li + li { border-top: 1px solid var(--line); }
.results a { display: block; padding: 13px 18px; color: var(--ink); }
.results a:hover { background: var(--tint); text-decoration: none; }
.results .where { font-size: 13px; color: var(--muted); }
.results .snip { margin-top: 4px; font-size: 14px; color: var(--muted); }
.plainlist { margin: 0; padding: 12px 18px 12px 36px; font-size: 14px; }
.plainlist li { margin: 4px 0; overflow-wrap: anywhere; }
.pager { display: flex; justify-content: space-between; gap: 12px; margin-top: 22px; font-size: 14px; }
footer.foot { border-top: 1px solid var(--line); padding: 18px 0 40px; color: var(--muted); font-size: 13px; }
#print-root { display: none; }

@media (max-width: 640px) {
  .top .wrap { gap: 10px; height: 56px; }
  .hero h1, .subject-head h1 { font-size: 24px; }
  .paper { padding: 18px 18px 22px; }
  .paper.md { font-size: 16px; }
  .sheet-head { grid-template-columns: minmax(0, 1fr); }
  .next a { grid-template-columns: 22px minmax(0, 1fr); }
  .next .age { grid-column: 2; }
  .bar { grid-template-columns: 88px minmax(0, 1fr) 40px; }
}

@page { size: A4; margin: 15mm 16mm 16mm; }
@media print {
  html, body { background: #fff !important; color: #000 !important; }
  .top, main, footer.foot { display: none !important; }
  #print-root { display: block; }
  .p-sheet { break-after: page; page-break-after: always; font: 11.5pt/1.42 Charter, "Iowan Old Style", Georgia, serif; color: #000; }
  .p-sheet:last-child { break-after: auto; page-break-after: auto; }
  .p-sheet > p:first-child { margin: 0 0 9pt; padding-bottom: 6pt; border-bottom: 1.2pt solid #000; font-size: 12.5pt; }
  .p-sheet h1 { font: 700 14pt/1.3 Helvetica, Arial, sans-serif; margin: 14pt 0 5pt; }
  .p-sheet h2 { font: 700 9.5pt/1.3 Helvetica, Arial, sans-serif; letter-spacing: .07em; text-transform: uppercase; margin: 11pt 0 3pt; color: #000; break-after: avoid; }
  .p-sheet h3 { font-size: 11.5pt; margin: 8pt 0 2pt; break-after: avoid; }
  .p-sheet p { margin: 4pt 0; }
  .p-sheet ul, .p-sheet ol { margin: 3pt 0; padding-left: 16pt; }
  .p-sheet li { margin: 1.5pt 0; }
  .p-sheet code { font-family: Menlo, Consolas, monospace; font-size: 9.5pt; background: none; padding: 0; }
  .p-sheet pre { margin: 6pt 0; padding: 0; background: none; font: 9.5pt/1.35 Menlo, Consolas, monospace; white-space: pre-wrap; break-inside: avoid; }
  .p-sheet table { display: table; border-collapse: collapse; margin: 6pt 0; font-size: 10.5pt; break-inside: avoid; }
  .p-sheet th, .p-sheet td { border: .6pt solid #000; padding: 2.5pt 6pt; background: none; }
  .p-sheet a { color: #000; }
}
</style>
</head>
<body>
<header class="top"><div class="wrap">
  <a class="brand" href="#/">Study Hub</a>
  <a class="navlink" id="navlib" href="#/library">Library</a>
  <div class="search"><input id="q" type="search" autocomplete="off" spellcheck="false"></div>
  <div class="lang" role="group" aria-label="Language">
    <button type="button" data-lang="en">EN</button><button type="button" data-lang="de">DE</button>
  </div>
</div></header>
<main><div class="wrap" id="app"></div></main>
<footer class="foot"><div class="wrap" id="foot"></div></footer>
<div id="print-root"></div>
<script id="data" type="application/json">__DATA__</script>
<script>
(function () {
'use strict';
const DATA = JSON.parse(document.getElementById('data').textContent);
const S = DATA.settings;
const store = {
  get(k) { try { return localStorage.getItem('studyhub.' + k); } catch (e) { return null; } },
  set(k, v) { try { localStorage.setItem('studyhub.' + k, v); } catch (e) { /* private mode */ } }
};
let lang = store.get('lang') || S.default_language || 'en';
if (lang !== 'en' && lang !== 'de') lang = 'en';

const STR = {
  en: {
    searchPh: 'Search all summaries', nextUp: 'Next up to handwrite', nextUpHint: 'Oldest first. Subjects take turns.',
    subjects: 'Subjects', summarized: 'Summarized', handwritten: 'Handwritten', reviewed: 'Reviewed',
    waitingMany: '{0} summaries are waiting to be handwritten', waitingOne: '1 summary is waiting to be handwritten',
    caughtUp: 'Everything is handwritten. Nothing is waiting.', nothingYet: 'No summaries yet',
    nothingYetSub: 'Save files in your University folder and run /update in Claude Code.',
    pace: 'At {0} minutes a day that is about {1} of handwriting.', oneDay: '1 day', nDays: '{0} days',
    lateCount: 'Waiting for more than {1} days: {0}.',
    pendingAll: 'New files not summarized yet: {0}. Run /update.',
    behind: 'Behind: {0} waiting more than {1} days', pendingNote: 'New files not summarized yet: {0}. Run /update.',
    upToDate: 'Up to date', toWrite: '{0} to handwrite', lastUpdate: 'Last update {0}', noUpdate: 'Nothing summarized yet',
    materials: '{0} materials', oneMaterial: '1 material', back: 'All subjects',
    master: 'Overview of the whole subject (MASTER)', noMaster: 'No overview yet. It is written when /update first processes this subject.',
    allSummaries: 'Summaries in order', noSummaries: 'No summaries in this subject yet.',
    paperLabel: 'Paper version: copy this by hand', detailsLabel: 'Details: for looking things up, not for copying',
    original: 'Original', inUni: 'In your University folder (open it in Finder)', print: 'Print paper version', printAll: 'Print all paper versions', printExam: 'Print exam sheet',
    examSheet: 'Exam sheet', examQuestions: 'Likely exam questions with model answers',
    noExam: 'No exam sheet yet. Run /exam {0} in Claude Code to build it.',
    examOn: 'Exam on {0}', examIn: 'in {0} days', examPeriod: 'Exam period: {0}',
    st_summarized: 'To handwrite', st_handwritten: 'Handwritten', st_reviewed: 'Reviewed',
    summarizedAgo: 'summarized {0}', today: 'today', yesterday: 'yesterday', daysAgo: '{0} days ago',
    waitingDays: 'waiting {0} days', changedHead: 'The original changed after you handwrote this.', changedPlain: 'The original changed.',
    results: '{0} results for "{1}"', oneResult: '1 result for "{1}"', noResults: 'Nothing found for "{0}".',
    inPaper: 'Paper version', inDetails: 'Details', inMaster: 'Overview', inExam: 'Exam sheet',
    showAll: 'Show all {0}', showLess: 'Show fewer', weak: 'Weak topics from quizzes', weakHint: 'From your /quiz results.',
    weakRow: '{0} of {1} right', unreadable: 'Files that could not be read', unmapped: 'New files without a subject',
    built: 'Dashboard built {0}. It is rebuilt every time you run a Study Hub command.',
    fallback: 'There is no English version of this text yet. Showing German.', prev: 'Previous', next: 'Next', notFound: 'This page does not exist.',
    pages: 'pages {0}',
    library: 'Library', libraryHint: 'Every summary as an illustrated PDF. Group, sort and filter as you like.',
    openPdf: 'Open PDF', downloadPdf: 'Download', pdfPages: '{0} PDF pages', noPdf: 'No PDF yet: run any Study Hub command in Claude Code to render it.',
    allPaper: 'All paper versions (PDF)', overviewPdf: 'Overview', examPdf: 'Exam sheet',
    groupBy: 'Group', sortBy: 'Sort', status: 'Status', type: 'Type', all: 'All',
    g_subject: 'by subject', g_status: 'by status', g_kind: 'by type', g_month: 'by month done', g_none: 'no groups',
    s_chapter: 'chapter order', s_date: 'lecture date', s_summarized: 'date done', s_handwritten: 'date handwritten', s_title: 'title',
    k_lecture: 'Lecture', k_script: 'Script chapter', k_exercise: 'Exercise', k_exam: 'Exam', k_notes: 'Notes', k_other: 'Other',
    lectureOn: 'lecture {0}', doneOn: 'done {0}', handOn: 'handwritten {0}', noDate: 'no date',
    times: 'Recommended writing times', timesHint: 'Free gaps in your Google Calendar (checked {0}). Each sheet takes about {1} minutes.',
    timesStale: 'Your calendar was last checked {0}. Run /status in Claude Code to refresh the times.',
    timesNone: 'No calendar data yet. Run /status in Claude Code and the hub suggests times from your Google Calendar.',
    inStudy: 'inside your study block {0}', noFree: 'No free time found that day.', noData: 'No calendar data for this day.',
    moved: '{0} moved to the next day.', review: 'review', todayCap: 'Today', tomorrowCap: 'Tomorrow', planned: 'Planned {0}',
    allDay: 'All day: {0}', inCal: 'in your Google Calendar',
    inCalOld: 'in your Google Calendar, but the event lists other sheets (run /status)',
    calEmpty: 'Study Hub event {0}: nothing left to write in it (run /status)',
    calClash: 'Study Hub event {0}: another event overlaps it now (run /status)'
  },
  de: {
    searchPh: 'Alle Zusammenfassungen durchsuchen', nextUp: 'Als Nächstes abschreiben', nextUpHint: 'Älteste zuerst. Die Fächer wechseln sich ab.',
    subjects: 'Fächer', summarized: 'Zusammengefasst', handwritten: 'Abgeschrieben', reviewed: 'Wiederholt',
    waitingMany: '{0} Zusammenfassungen warten aufs Abschreiben', waitingOne: '1 Zusammenfassung wartet aufs Abschreiben',
    caughtUp: 'Alles ist abgeschrieben. Nichts wartet.', nothingYet: 'Noch keine Zusammenfassungen',
    nothingYetSub: 'Speichere Dateien in deinem University-Ordner und starte /update in Claude Code.',
    pace: 'Bei {0} Minuten pro Tag sind das etwa {1} Abschreiben.', oneDay: '1 Tag', nDays: '{0} Tage',
    lateCount: 'Seit mehr als {1} Tagen wartend: {0}.',
    pendingAll: 'Neue Dateien, noch nicht zusammengefasst: {0}. Starte /update.',
    behind: 'Im Rückstand: {0} warten länger als {1} Tage', pendingNote: 'Neue Dateien, noch nicht zusammengefasst: {0}. Starte /update.',
    upToDate: 'Auf dem Stand', toWrite: '{0} abzuschreiben', lastUpdate: 'Letzte Aktualisierung {0}', noUpdate: 'Noch nichts zusammengefasst',
    materials: '{0} Materialien', oneMaterial: '1 Material', back: 'Alle Fächer',
    master: 'Überblick über das ganze Fach (MASTER)', noMaster: 'Noch kein Überblick. Er entsteht, sobald /update dieses Fach zum ersten Mal verarbeitet.',
    allSummaries: 'Zusammenfassungen der Reihe nach', noSummaries: 'In diesem Fach gibt es noch keine Zusammenfassungen.',
    paperLabel: 'Papierversion: genau so abschreiben', detailsLabel: 'Details: zum Nachschlagen, nicht zum Abschreiben',
    original: 'Original', inUni: 'In deinem University-Ordner (im Finder öffnen)', print: 'Papierversion drucken', printAll: 'Alle Papierversionen drucken', printExam: 'Prüfungsblatt drucken',
    examSheet: 'Prüfungsblatt', examQuestions: 'Wahrscheinliche Prüfungsfragen mit Musterantworten',
    noExam: 'Noch kein Prüfungsblatt. Starte /exam {0} in Claude Code.',
    examOn: 'Prüfung am {0}', examIn: 'in {0} Tagen', examPeriod: 'Prüfungszeitraum: {0}',
    st_summarized: 'Abzuschreiben', st_handwritten: 'Abgeschrieben', st_reviewed: 'Wiederholt',
    summarizedAgo: 'zusammengefasst {0}', today: 'heute', yesterday: 'gestern', daysAgo: 'vor {0} Tagen',
    waitingDays: 'wartet seit {0} Tagen', changedHead: 'Das Original hat sich geändert, nachdem du es abgeschrieben hast.', changedPlain: 'Das Original hat sich geändert.',
    results: '{0} Treffer für „{1}“', oneResult: '1 Treffer für „{1}“', noResults: 'Nichts gefunden für „{0}“.',
    inPaper: 'Papierversion', inDetails: 'Details', inMaster: 'Überblick', inExam: 'Prüfungsblatt',
    showAll: 'Alle {0} anzeigen', showLess: 'Weniger anzeigen', weak: 'Schwache Themen aus dem Quiz', weakHint: 'Aus deinen /quiz-Ergebnissen.',
    weakRow: '{0} von {1} richtig', unreadable: 'Dateien, die nicht gelesen werden konnten', unmapped: 'Neue Dateien ohne Fach',
    built: 'Dashboard erstellt am {0}. Es wird bei jedem Study-Hub-Befehl neu gebaut.',
    fallback: 'Für diesen Text gibt es noch keine deutsche Fassung. Die englische wird angezeigt.', prev: 'Zurück', next: 'Weiter', notFound: 'Diese Seite gibt es nicht.',
    pages: 'Seiten {0}',
    library: 'Bibliothek', libraryHint: 'Jede Zusammenfassung als illustriertes PDF. Gruppieren, sortieren und filtern, wie du willst.',
    openPdf: 'PDF öffnen', downloadPdf: 'Herunterladen', pdfPages: '{0} PDF-Seiten', noPdf: 'Noch kein PDF: Starte einen Study-Hub-Befehl in Claude Code, dann entsteht es.',
    allPaper: 'Alle Papierversionen (PDF)', overviewPdf: 'Überblick', examPdf: 'Prüfungsblatt',
    groupBy: 'Gruppieren', sortBy: 'Sortieren', status: 'Status', type: 'Art', all: 'Alle',
    g_subject: 'nach Fach', g_status: 'nach Status', g_kind: 'nach Art', g_month: 'nach Monat (erledigt)', g_none: 'ohne Gruppen',
    s_chapter: 'Kapitelreihenfolge', s_date: 'Vorlesungsdatum', s_summarized: 'Datum erledigt', s_handwritten: 'Datum abgeschrieben', s_title: 'Titel',
    k_lecture: 'Vorlesung', k_script: 'Skriptkapitel', k_exercise: 'Übung', k_exam: 'Klausur', k_notes: 'Notizen', k_other: 'Sonstiges',
    lectureOn: 'Vorlesung {0}', doneOn: 'erledigt {0}', handOn: 'abgeschrieben {0}', noDate: 'ohne Datum',
    times: 'Empfohlene Schreibzeiten', timesHint: 'Freie Lücken in deinem Google Kalender (geprüft {0}). Ein Blatt dauert etwa {1} Minuten.',
    timesStale: 'Dein Kalender wurde zuletzt {0} geprüft. Starte /status in Claude Code, um die Zeiten zu aktualisieren.',
    timesNone: 'Noch keine Kalenderdaten. Starte /status in Claude Code, dann schlägt der Hub Zeiten aus deinem Google Kalender vor.',
    inStudy: 'in deinem Lernblock {0}', noFree: 'An diesem Tag keine freie Zeit gefunden.', noData: 'Keine Kalenderdaten für diesen Tag.',
    moved: '{0} auf den nächsten Tag verschoben.', review: 'wiederholen', todayCap: 'Heute', tomorrowCap: 'Morgen', planned: 'Geplant {0}',
    allDay: 'Ganztägig: {0}', inCal: 'in deinem Google Kalender',
    inCalOld: 'in deinem Google Kalender, aber der Termin nennt andere Blätter (/status ausführen)',
    calEmpty: 'Study-Hub-Termin {0}: nichts mehr darin zu schreiben (/status ausführen)',
    calClash: 'Study-Hub-Termin {0}: ein anderer Termin überschneidet sich jetzt damit (/status ausführen)'
  }
};
function t(key) {
  let s = (STR[lang] && STR[lang][key]) || STR.en[key] || key;
  for (let i = 1; i < arguments.length; i++) s = s.split('{' + (i - 1) + '}').join(arguments[i]);
  return s;
}
function esc(s) {
  return String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}
function pick(obj) { return obj ? (obj[lang] || obj.en || obj.de || null) : null; }
function isFallback(obj) { return !!obj && !obj[lang] && !!(obj.en || obj.de); }
function fallbackNote(obj) { return isFallback(obj) ? '<p class="fallback">' + esc(t('fallback')) + '</p>' : ''; }

const DAY = 86400000;
function parseDate(iso) { const p = String(iso).split('-'); return new Date(+p[0], +p[1] - 1, +p[2]); }
function startOfToday() { const n = new Date(); return new Date(n.getFullYear(), n.getMonth(), n.getDate()); }
function daysSince(iso) { return iso ? Math.round((startOfToday() - parseDate(iso)) / DAY) : null; }
function locale() { return lang === 'de' ? 'de-DE' : 'en-GB'; }
function fmtDate(iso) { return iso ? parseDate(iso).toLocaleDateString(locale(), { day: 'numeric', month: 'short', year: 'numeric' }) : ''; }
function ago(iso) {
  const d = daysSince(iso);
  if (d === null) return '';
  if (d <= 0) return t('today');
  if (d === 1) return t('yesterday');
  return t('daysAgo', d);
}

const subjBy = {}; DATA.subjects.forEach(s => { subjBy[s.slug] = s; });
const matBy = {}; DATA.materials.forEach(m => { matBy[m.id] = m; });
function mTitle(m) { return (lang === 'de' && m.title_de) ? m.title_de : m.title; }
function mName(m) { return (m.label ? m.label + ' · ' : '') + mTitle(m); }
function isLate(m) { return !m.handwritten && daysSince(m.summarized) > S.stale_days; }
function handwriteQueue() {
  // oldest first; summarized on the same day: take turns through the subjects, each in lecture order
  const subjectOrder = {}, rank = {}, count = {};
  DATA.subjects.forEach((s, i) => { subjectOrder[s.slug] = i; });
  const waiting = DATA.materials.filter(m => !m.handwritten);
  waiting.forEach(m => { count[m.subject] = (count[m.subject] || 0) + 1; rank[m.id] = count[m.subject]; });
  return waiting.slice().sort((a, b) => (a.summarized || '').localeCompare(b.summarized || '') || rank[a.id] - rank[b.id] ||
    (subjectOrder[a.subject] || 0) - (subjectOrder[b.subject] || 0));
}
function mHref(m) { return '#/m/' + encodeURIComponent(m.id); }
function sHref(slug) { return '#/s/' + encodeURIComponent(slug); }

function stats(slug) {
  const ms = DATA.materials.filter(m => m.subject === slug);
  const pending = subjBy[slug].pending.length;
  const waiting = ms.filter(m => !m.handwritten);
  return {
    ms: ms, pending: pending, total: ms.length + pending, summarized: ms.length,
    handwritten: ms.filter(m => m.handwritten).length, reviewed: ms.filter(m => m.reviewed).length,
    waiting: waiting.length, late: waiting.filter(isLate).length,
    last: ms.reduce((a, m) => ((m.summarized || '') > a ? m.summarized : a), '')
  };
}
function bar(cls, label, n, total) {
  const pct = total ? Math.round(100 * n / total) : 0;
  return '<div class="bar ' + cls + '"><span>' + esc(label) + '</span><span class="track"><span class="fill" style="width:' + pct +
    '%"></span></span><span class="num">' + n + ' / ' + total + '</span></div>';
}
function bars(st) {
  return '<div class="bars">' + bar('b1', t('summarized'), st.summarized, st.total) + bar('b2', t('handwritten'), st.handwritten, st.total) +
    bar('b3', t('reviewed'), st.reviewed, st.total) + '</div>';
}
function examLine(s) {
  if (s.exam_date) {
    const d = -daysSince(s.exam_date);
    return t('examOn', fmtDate(s.exam_date)) + (d >= 0 ? ' (' + t('examIn', d) + ')' : '');
  }
  return S.exam_period ? t('examPeriod', S.exam_period) : '';
}

// ---------------------------------------------------------------- views
function pdfOf(obj) { return obj ? (obj[lang] || obj.en || obj.de || null) : null; }
function pdfButtons(p) {
  if (!p) return '';
  return '<a class="btn primary" href="' + esc(p.href) + '" target="_blank" rel="noopener">' + esc(t('openPdf')) + '</a>' +
    '<a class="btn" href="' + esc(p.href) + '" download="' + esc(p.name || '') + '">' + esc(t('downloadPdf')) + '</a>';
}
function pdfFrame(p) { return p ? '<div class="pdfwrap"><iframe class="pdf" src="' + esc(p.href) + '#view=FitH" title="PDF" loading="lazy"></iframe></div>' : ''; }
function dayName(iso) {
  const d = daysSince(iso);
  if (d === 0) return t('todayCap');
  if (d === -1) return t('tomorrowCap');
  return parseDate(iso).toLocaleDateString(locale(), { weekday: 'long' });
}
function plannedFor(id) {
  for (const d of DATA.plan) {
    if (daysSince(d.date) > 0) continue;
    for (const se of d.sessions) if (se.items.some(x => x.id === id)) return dayName(d.date) + ' ' + se.start;
  }
  return null;
}
function itemName(x) {
  const m = matBy[x.id];
  if (!m) return esc(x.id);
  const subj = subjBy[m.subject] ? subjBy[m.subject].short : m.subject;
  return '<a href="' + mHref(m) + '">' + esc(subj + ' ' + mName(m)) + '</a>' + (x.kind === 'review' ? ' <span class="where">(' + esc(t('review')) + ')</span>' : '');
}
function planSection() {
  let h = '<section class="section"><h2>' + esc(t('times')) + '</h2>';
  if (!DATA.calendar) return h + '<p class="hint">' + esc(t('timesNone')) + '</p></section>';
  const checked = DATA.calendar.checked.replace('T', ' ');
  const age = (new Date() - new Date(DATA.calendar.checked)) / 3600000;
  h += '<p class="hint">' + esc(age > 24 ? t('timesStale', checked) : t('timesHint', checked, S.minutes_per_summary)) + '</p><div class="card"><ul class="days">';
  let n = 0;
  DATA.plan.forEach(d => {
    if (daysSince(d.date) > 0 || n >= 7) return;
    n++;
    let body = '';
    d.sessions.forEach(se => {
      body += '<div class="sess"><span class="tm">' + esc(se.start + '–' + se.end) + '</span>' + se.items.map(itemName).join(', ') +
        (se.where === 'study' ? ' <span class="where">· ' + esc(t('inStudy', se.block ? se.block.join('–') : '')) + '</span>' : '') +
        (se.where === 'calendar' ? ' <span class="where">· ' + (se.event_ok === false ? esc(t('inCalOld')) : '✓ ' + esc(t('inCal'))) + '</span>' : '') + '</div>';
    });
    (d.events || []).forEach(ev => {
      if (ev.state === 'empty' || ev.state === 'clash')
        body += '<div class="none">' + esc(t(ev.state === 'empty' ? 'calEmpty' : 'calClash', ev.start + '–' + ev.end)) + '</div>';
    });
    if (!d.known) body += '<div class="none">' + esc(t('noData')) + '</div>';
    else if (!d.sessions.length && !d.unplaced.length && !body) body += '<div class="none">–</div>';
    else if (d.unplaced.length) body += '<div class="none">' + esc(d.sessions.length ? t('moved', d.unplaced.length) : t('noFree') + ' ' + t('moved', d.unplaced.length)) + '</div>';
    if (d.allday && d.allday.length) body += '<div class="none">' + esc(t('allDay', d.allday.join(', '))) + '</div>';
    h += '<li><div class="d">' + esc(dayName(d.date)) + '<small>' + esc(fmtDate(d.date)) + '</small></div><div>' + body + '</div></li>';
  });
  return h + '</ul></div></section>';
}
function subjIdx(slug) { return DATA.subjects.findIndex(s => s.slug === slug); }
function libRow(m) {
  const p = pdfOf(m.pdf), s = subjBy[m.subject];
  const chip = isLate(m) ? '<span class="chip late">' + esc(t('waitingDays', daysSince(m.summarized))) + '</span>'
    : '<span class="chip ' + esc(m.status) + '">' + esc(t('st_' + m.status)) + '</span>';
  const meta = [esc(s ? s.short : m.subject), esc(t('k_' + (m.kind || 'other')))];
  meta.push(esc(m.date ? t('lectureOn', fmtDate(m.date)) : t('noDate')));
  if (m.summarized) meta.push(esc(t('doneOn', fmtDate(m.summarized))));
  if (m.handwritten) meta.push(esc(t('handOn', fmtDate(m.handwritten))));
  if (p && p.pages) meta.push(esc(t('pdfPages', p.pages)));
  const plan = plannedFor(m.id);
  return '<div class="lrow"><span class="bar" style="background:' + esc(s ? s.color : '#888') + '"></span><div class="main"><a href="' + mHref(m) + '">' +
    esc(mName(m)) + '</a><div class="meta2">' + chip + (plan ? '<span class="chip plan">' + esc(t('planned', plan)) + '</span>' : '') +
    meta.map(x => '<span>' + x + '</span>').join('') + '</div></div><div class="acts">' + (p ? pdfButtons(p) : '<span class="where">' + esc(t('noPdf')) + '</span>') + '</div></div>';
}
function docRow(s, label, p) {
  return '<div class="lrow doc"><span class="bar" style="background:' + esc(s.color) + '"></span><div class="main"><a href="' + esc(p.href) +
    '" target="_blank" rel="noopener">' + esc(label) + '</a><div class="meta2"><span>' + esc(s.short) + '</span>' + (p.pages ? '<span>' + esc(t('pdfPages', p.pages)) + '</span>' : '') +
    '</div></div><div class="acts">' + pdfButtons(p) + '</div></div>';
}
function viewLibrary() {
  const g = store.get('libGroup') || 'subject', so = store.get('libSort') || 'chapter';
  const fs = store.get('libStatus') || 'all', fk = store.get('libKind') || 'all';
  const sel = (key, val, opts) => '<select data-lib="' + key + '">' + opts.map(o => '<option value="' + o[0] + '"' + (o[0] === val ? ' selected' : '') + '>' + esc(o[1]) + '</option>').join('') + '</select>';
  let h = '<section class="hero"><h1>' + esc(t('library')) + '</h1><p class="sub">' + esc(t('libraryHint')) + '</p></section><div class="lib-controls">' +
    '<label>' + esc(t('groupBy')) + sel('Group', g, [['subject', t('g_subject')], ['status', t('g_status')], ['kind', t('g_kind')], ['month', t('g_month')], ['none', t('g_none')]]) + '</label>' +
    '<label>' + esc(t('sortBy')) + sel('Sort', so, [['chapter', t('s_chapter')], ['date', t('s_date')], ['summarized', t('s_summarized')], ['handwritten', t('s_handwritten')], ['title', t('s_title')]]) + '</label>' +
    '<label>' + esc(t('status')) + sel('Status', fs, [['all', t('all')], ['summarized', t('st_summarized')], ['handwritten', t('st_handwritten')], ['reviewed', t('st_reviewed')]]) + '</label>' +
    '<label>' + esc(t('type')) + sel('Kind', fk, [['all', t('all')]].concat(['lecture', 'script', 'exercise', 'exam', 'notes', 'other'].map(k => [k, t('k_' + k)]))) + '</label></div>';
  let ms = DATA.materials.filter(m => (fs === 'all' || m.status === fs) && (fk === 'all' || m.kind === fk));
  const byChapter = (a, b) => subjIdx(a.subject) - subjIdx(b.subject) || a.order - b.order;
  const desc = k => (a, b) => (b[k] || '').localeCompare(a[k] || '') || byChapter(a, b);
  const cmp = { chapter: byChapter, date: desc('date'), summarized: desc('summarized'), handwritten: desc('handwritten'),
    title: (a, b) => mTitle(a).localeCompare(mTitle(b), locale()) }[so] || byChapter;
  ms = ms.slice().sort(cmp);
  const groups = [], index = {};
  const keyOf = m => g === 'subject' ? m.subject : g === 'status' ? m.status : g === 'kind' ? (m.kind || 'other') : g === 'month' ? (m.summarized || '').slice(0, 7) : 'all';
  ms.forEach(m => { const k = keyOf(m); if (!(k in index)) { index[k] = groups.length; groups.push({ key: k, items: [] }); } groups[index[k]].items.push(m); });
  if (g === 'subject') groups.sort((a, b) => subjIdx(a.key) - subjIdx(b.key));
  if (g === 'status') groups.sort((a, b) => ['summarized', 'handwritten', 'reviewed'].indexOf(a.key) - ['summarized', 'handwritten', 'reviewed'].indexOf(b.key));
  if (g === 'month') groups.sort((a, b) => b.key.localeCompare(a.key));
  if (g === 'subject' && fs === 'all' && fk === 'all') DATA.subjects.forEach(s => { if (!(s.slug in index)) groups.push({ key: s.slug, items: [] }); });
  groups.forEach(gr => {
    let title = gr.key, sw = '';
    if (g === 'subject' && subjBy[gr.key]) { title = subjBy[gr.key].name; sw = '<span class="sw" style="background:' + esc(subjBy[gr.key].color) + '"></span>'; }
    else if (g === 'status') title = t('st_' + gr.key);
    else if (g === 'kind') title = t('k_' + gr.key);
    else if (g === 'month') title = gr.key ? parseDate(gr.key + '-01').toLocaleDateString(locale(), { month: 'long', year: 'numeric' }) : t('noDate');
    else title = t('all');
    let rows = '';
    if (g === 'subject' && subjBy[gr.key]) {
      const s = subjBy[gr.key];
      const mp = pdfOf(s.pdf_master), ep = pdfOf(s.pdf_exam), ap = pdfOf(s.pdf_all);
      if (mp) rows += docRow(s, '00 · ' + t('overviewPdf'), mp);
      if (ap && fs === 'all' && fk === 'all') rows += docRow(s, t('allPaper'), ap);
      if (ep) rows += docRow(s, t('examPdf'), ep);
    }
    rows += gr.items.map(libRow).join('');
    if (!rows) return;
    h += '<section class="lgroup"><h3>' + sw + esc(title) + ' <span class="cnt">' + gr.items.length + '</span></h3><div class="card">' + rows + '</div></section>';
  });
  return h;
}
function viewHome() {
  const all = DATA.materials;
  const waiting = handwriteQueue();
  const late = waiting.filter(isLate).length;
  const pending = DATA.subjects.reduce((n, s) => n + s.pending.length, 0) + DATA.pending_unmapped.length;
  const now = new Date().toLocaleDateString(locale(), { weekday: 'long', day: 'numeric', month: 'long' });
  let head, sub = [];
  if (!all.length) { head = t('nothingYet'); sub.push(t('nothingYetSub')); }
  else if (!waiting.length) head = t('caughtUp');
  else {
    head = waiting.length === 1 ? t('waitingOne') : t('waitingMany', waiting.length);
    const sheets = waiting.reduce((n, m) => n + (m.sheets || 1), 0);
    const perDay = Math.max(1, Math.floor(S.daily_minutes / S.minutes_per_summary));
    const days = Math.ceil(sheets / perDay);
    sub.push(t('pace', S.daily_minutes, days === 1 ? t('oneDay') : t('nDays', days)));
    if (late) sub.push(t('lateCount', late, S.stale_days));
  }
  if (pending) sub.push(t('pendingAll', pending));
  let h = '<section class="hero"><p class="eyebrow">' + esc(now) + '</p><h1>' + esc(head) + '</h1>' +
    (sub.length ? '<p class="sub">' + esc(sub.join(' ')) + '</p>' : '') + '</section>';
  if (waiting.length) h += planSection();

  if (waiting.length) {
    const showAll = store.get('nextAll') === '1';
    const list = showAll ? waiting : waiting.slice(0, 6);
    h += '<section class="section"><h2>' + esc(t('nextUp')) + '</h2><p class="hint">' + esc(t('nextUpHint')) + '</p><div class="card"><ol class="next">';
    list.forEach((m, i) => {
      const d = daysSince(m.summarized);
      h += '<li><a href="' + mHref(m) + '"><span class="n">' + (i + 1) + '</span><span class="what"><b>' + esc(mName(m)) +
        '</b><span class="subj">' + esc(subjBy[m.subject] ? subjBy[m.subject].name : m.subject) + '</span></span><span class="age' +
        (isLate(m) ? ' late' : '') + '">' + esc(isLate(m) ? t('waitingDays', d) : t('summarizedAgo', ago(m.summarized))) + '</span></a></li>';
    });
    h += '</ol>';
    if (waiting.length > 6) h += '<button type="button" class="more" data-toggle-next>' + esc(showAll ? t('showLess') : t('showAll', waiting.length)) + '</button>';
    h += '</div></section>';
  }

  h += '<section class="section"><h2>' + esc(t('subjects')) + '</h2><p class="hint"></p><div class="grid">';
  DATA.subjects.forEach(s => {
    const st = stats(s.slug);
    let flag;
    if (st.late) flag = '<div class="flag behind">' + esc(t('behind', st.late, S.stale_days)) + '</div>';
    else if (st.pending) flag = '<div class="flag pending">' + esc(t('pendingNote', st.pending)) + '</div>';
    else if (st.waiting) flag = '<div class="flag pending">' + esc(t('toWrite', st.waiting)) + '</div>';
    else if (st.total) flag = '<div class="flag fine">' + esc(t('upToDate')) + '</div>';
    else flag = '';
    if (st.late && st.pending) flag += '<div class="flag pending">' + esc(t('pendingNote', st.pending)) + '</div>';
    const ex = examLine(s);
    h += '<a class="card subject" href="' + sHref(s.slug) + '"><h3>' + esc(s.name) + '</h3><p class="count">' +
      esc(st.total === 1 ? t('oneMaterial') : t('materials', st.total)) + (s.exam_date ? ' · ' + esc(ex) : '') + '</p>' + bars(st) + flag +
      '<p class="last">' + esc(st.last ? t('lastUpdate', ago(st.last)) : t('noUpdate')) + '</p></a>';
  });
  h += '</div></section>';

  if (DATA.weak.length) {
    h += '<section class="section"><h2>' + esc(t('weak')) + '</h2><p class="hint">' + esc(t('weakHint')) + '</p><div class="card"><ul class="plainlist">';
    DATA.weak.forEach(w => {
      const m = matBy[w.material];
      const name = esc((subjBy[w.subject] ? subjBy[w.subject].short : w.subject) + ': ' + w.topic);
      h += '<li>' + (m ? '<a href="' + mHref(m) + '">' + name + '</a>' : name) + ' <span style="color:var(--muted)">(' +
        esc(t('weakRow', w.right, w.n)) + ')</span></li>';
    });
    h += '</ul></div></section>';
  }
  if (DATA.pending_unmapped.length) h += fileList(t('unmapped'), DATA.pending_unmapped.map(p => ({ path: p })));
  if (DATA.unreadable.length) h += fileList(t('unreadable'), DATA.unreadable);
  return h;
}
function fileList(title, rows) {
  let h = '<section class="section"><h2>' + esc(title) + '</h2><p class="hint"></p><div class="card"><ul class="plainlist">';
  rows.forEach(r => { h += '<li>' + esc(r.path) + (r.reason ? ' <span style="color:var(--muted)">(' + esc(r.reason) + ')</span>' : '') + '</li>'; });
  return h + '</ul></div></section>';
}

function sheet(m, standalone) {
  const a = pick(m.a), b = pick(m.b), pdf = pdfOf(m.pdf), plan = plannedFor(m.id);
  const chip = isLate(m)
    ? '<span class="chip late">' + esc(t('waitingDays', daysSince(m.summarized))) + '</span>'
    : '<span class="chip ' + esc(m.status) + '">' + esc(t('st_' + m.status)) + '</span>';
  let h = '<article class="card sheet" id="m-' + esc(m.id) + '"><div class="sheet-head"><div><div class="tags">' +
    (m.label ? '<span class="label">' + esc(m.label) + '</span>' : '') + chip + '<span>' + esc(t('summarizedAgo', ago(m.summarized))) + '</span>' +
    (m.pages ? '<span>' + esc(t('pages', m.pages)) + '</span>' : '') + (pdf && pdf.pages ? '<span>' + esc(t('pdfPages', pdf.pages)) + '</span>' : '') +
    (plan ? '<span class="chip plan">' + esc(t('planned', plan)) + '</span>' : '') + '</div><h3>' +
    (standalone ? esc(mTitle(m)) : '<a href="' + mHref(m) + '">' + esc(mTitle(m)) + '</a>') + '</h3><div class="sources">' + esc(t('original')) + ': ' +
    m.sources.map(s => '<span class="src" title="' + esc(t('inUni')) + '">' +
      esc(s.path + (s.pages ? ' (' + t('pages', s.pages) + ')' : '')) + '</span>').join('') +
    '</div></div><div class="acts">' + (pdf ? pdfButtons(pdf) : '<button type="button" class="btn" data-print="m:' + esc(m.id) + '">' + esc(t('print')) + '</button>') + '</div></div>';
  if (m.update_note) {
    h += '<div class="changed"><strong>' + esc(m.prev_handwritten ? t('changedHead') : t('changedPlain')) + '</strong> ' + esc(m.update_note) + '</div>';
  }
  if (pdf) {
    if (standalone) h += pdfFrame(pdf);
    return h + '</article>';
  }
  h += '<div class="band">' + esc(t('paperLabel')) + '</div><div class="paper md">' + fallbackNote(m.a) + (a || '') + '</div>';
  if (b) h += '<details class="fold"' + (standalone ? ' open' : '') + '><summary>' + esc(t('detailsLabel')) + '</summary><div class="md">' + b + '</div></details>';
  return h + '</article>';
}

function viewSubject(slug) {
  const s = subjBy[slug];
  if (!s) return notFound();
  const st = stats(slug);
  const ex = examLine(s);
  let h = '<div class="subject-head"><a class="crumb" href="#/">← ' + esc(t('back')) + '</a><h1>' + esc(s.name) + '</h1><p class="meta">' +
    esc(st.total === 1 ? t('oneMaterial') : t('materials', st.total)) + (ex ? ' · ' + esc(ex) : '') +
    (st.last ? ' · ' + esc(t('lastUpdate', ago(st.last))) : '') + '</p><div class="subject-bars">' + bars(st) + '</div><div class="actions">' +
    (pdfOf(s.pdf_all) ? '<a class="btn primary" href="' + esc(pdfOf(s.pdf_all).href) + '" target="_blank" rel="noopener">' + esc(t('allPaper')) + '</a>'
      : (st.ms.length ? '<button type="button" class="btn primary" data-print="s:' + esc(slug) + '">' + esc(t('printAll')) + '</button>' : '')) +
    '<a class="btn" href="' + sHref(slug) + '/exam">' + esc(t('examSheet')) + '</a></div>';
  if (st.late) h += '<div class="notice warn"><strong>' + esc(t('behind', st.late, S.stale_days)) + '</strong></div>';
  if (st.pending) {
    h += '<div class="notice plain">' + esc(t('pendingNote', st.pending)) + '<ul>' + s.pending.map(p => '<li>' + esc(p) + '</li>').join('') + '</ul></div>';
  }
  h += '</div>';
  const master = pick(s.master), mpdf = pdfOf(s.pdf_master);
  if (mpdf) h += '<section class="section"><div class="card"><details class="fold"><summary>' + esc(t('master')) + '</summary><div class="md"><div class="acts" style="justify-content:flex-start">' +
    pdfButtons(mpdf) + '</div>' + pdfFrame(mpdf) + '</div></details></div></section>';
  else h += '<section class="section"><div class="card"><details class="fold" open><summary>' + esc(t('master')) + '</summary><div class="md">' +
    (master ? fallbackNote(s.master) + master : '<p style="color:var(--muted)">' + esc(t('noMaster')) + '</p>') + '</div></details></div></section>';
  h += '<section class="section"><h2>' + esc(t('allSummaries')) + '</h2>';
  if (!st.ms.length) h += '<p class="hint">' + esc(t('noSummaries')) + '</p>';
  else {
    h += '<div class="toc">' + st.ms.map(m => '<a class="' + (m.handwritten ? 'done' : '') + '" href="' + mHref(m) + '" data-jump="m-' + esc(m.id) +
      '">' + esc(m.label || mTitle(m)) + '</a>').join('') + '</div>';
    h += st.ms.map(m => sheet(m, false)).join('');
  }
  return h + '</section>';
}

function viewMaterial(id) {
  const m = matBy[id];
  if (!m) return notFound();
  const s = subjBy[m.subject];
  const ms = DATA.materials.filter(x => x.subject === m.subject);
  const i = ms.indexOf(m);
  let h = '<a class="crumb" href="' + sHref(m.subject) + '">← ' + esc(s ? s.name : m.subject) + '</a>' + sheet(m, true) + '<div class="pager"><span>';
  if (i > 0) h += '<a href="' + mHref(ms[i - 1]) + '">← ' + esc(mName(ms[i - 1])) + '</a>';
  h += '</span><span>';
  if (i < ms.length - 1) h += '<a href="' + mHref(ms[i + 1]) + '">' + esc(mName(ms[i + 1])) + ' →</a>';
  return h + '</span></div>';
}

function viewExam(slug) {
  const s = subjBy[slug];
  if (!s) return notFound();
  const ex = pick(s.exam);
  let h = '<div class="subject-head"><a class="crumb" href="' + sHref(slug) + '">← ' + esc(s.name) + '</a><h1>' + esc(t('examSheet')) + ': ' + esc(s.name) + '</h1>';
  const line = examLine(s);
  if (line) h += '<p class="meta">' + esc(line) + '</p>';
  if (!ex) return h + '</div><div class="notice plain">' + esc(t('noExam', slug)) + '</div>';
  const epdf = pdfOf(s.pdf_exam);
  if (epdf) return h + '<div class="actions">' + pdfButtons(epdf) + '</div></div>' + pdfFrame(epdf);
  h += '<div class="actions"><button type="button" class="btn primary" data-print="e:' + esc(slug) + '">' + esc(t('printExam')) + '</button></div></div>';
  h += '<article class="card sheet"><div class="band">' + esc(t('paperLabel')) + '</div><div class="paper md">' + fallbackNote(s.exam) + ex.a + '</div></article>';
  if (ex.b) h += '<section class="section"><div class="card"><details class="fold" open><summary>' + esc(t('examQuestions')) + '</summary><div class="md">' + ex.b + '</div></details></div></section>';
  return h;
}

function notFound() { return '<p>' + esc(t('notFound')) + '</p><p><a href="#/">← ' + esc(t('back')) + '</a></p>'; }

// ---------------------------------------------------------------- search
let index = null, indexLang = null;
function plain(htmlText) { const d = document.createElement('div'); d.innerHTML = (htmlText || '').replace(/<\/(li|p|h[1-6]|td|th|tr|pre|blockquote)>|<br>/g, '$& '); return d.textContent.replace(/\s+/g, ' ').trim(); }
function fold(s) { return s.toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, ''); }
function buildIndex() {
  if (index && indexLang === lang) return;
  index = []; indexLang = lang;
  const add = (title, where, href, htmlText, subject) => {
    const text = plain(htmlText);
    if (text) index.push({ title: title, where: where, href: href, text: text, folded: fold(title + ' ' + text), subject: subject });
  };
  DATA.materials.forEach(m => {
    const sn = subjBy[m.subject] ? subjBy[m.subject].short : m.subject;
    add(mName(m), t('inPaper'), mHref(m), pick(m.a), sn);
    add(mName(m), t('inDetails'), mHref(m), pick(m.b), sn);
  });
  DATA.subjects.forEach(s => {
    add(s.name, t('inMaster'), sHref(s.slug), pick(s.master), s.short);
    const ex = pick(s.exam);
    if (ex) add(s.name, t('inExam'), sHref(s.slug) + '/exam', ex.a + ' ' + ex.b, s.short);
  });
}
function viewSearch(q) {
  buildIndex();
  const terms = fold(q).split(/\s+/).filter(Boolean);
  if (!terms.length) return viewHome();
  const hits = index.filter(d => terms.every(x => d.folded.indexOf(x) !== -1));
  const re = new RegExp('(' + q.trim().split(/\s+/).filter(Boolean).map(x => x.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('|') + ')', 'gi');
  let h = '<section class="hero"><h1>' + esc(hits.length ? (hits.length === 1 ? t('oneResult', 1, q) : t('results', hits.length, q)) : t('noResults', q)) + '</h1></section>';
  if (!hits.length) return h;
  h += '<div class="card"><ul class="results">';
  hits.slice(0, 60).forEach(d => {
    let at = d.text.toLowerCase().indexOf(q.trim().split(/\s+/)[0].toLowerCase());
    if (at < 0) at = 0;
    const from = Math.max(0, at - 70);
    const snip = (from > 0 ? '…' : '') + d.text.slice(from, at + 150) + (at + 150 < d.text.length ? '…' : '');
    h += '<li><a href="' + d.href + '"><strong>' + esc(d.title).replace(re, '<mark>$1</mark>') + '</strong><div class="where">' + esc(d.subject) + ' · ' +
      esc(d.where) + '</div><div class="snip">' + esc(snip).replace(re, '<mark>$1</mark>') + '</div></a></li>';
  });
  return h + '</ul></div>';
}

// ---------------------------------------------------------------- print
let printArmed = false;
function printSheet(htmlText) { return '<section class="p-sheet">' + (htmlText || '') + '</section>'; }
function fillPrint(target) {
  const kind = target.slice(0, 1), key = target.slice(2);
  let h = '';
  if (kind === 'm' && matBy[key]) h = printSheet(pick(matBy[key].a));
  else if (kind === 's') h = DATA.materials.filter(m => m.subject === key).map(m => printSheet(pick(m.a))).join('');
  else if (kind === 'e' && subjBy[key] && pick(subjBy[key].exam)) h = printSheet(pick(subjBy[key].exam).a);
  document.getElementById('print-root').innerHTML = h;
  return !!h;
}
function routeTarget() {
  const r = route();
  if (r.name === 'material') return 'm:' + r.arg;
  if (r.name === 'subject') return 's:' + r.arg;
  if (r.name === 'exam') return 'e:' + r.arg;
  return '';
}
window.addEventListener('beforeprint', () => { if (!printArmed) fillPrint(routeTarget()); });
window.addEventListener('afterprint', () => { printArmed = false; });

// ---------------------------------------------------------------- routing
function route() {
  const parts = (location.hash || '#/').replace(/^#\/?/, '').split('/').map(decodeURIComponent);
  if (parts[0] === 's' && parts[1]) return parts[2] === 'exam' ? { name: 'exam', arg: parts[1] } : { name: 'subject', arg: parts[1] };
  if (parts[0] === 'm' && parts[1]) return { name: 'material', arg: parts.slice(1).join('/') };
  if (parts[0] === 'search') return { name: 'search', arg: parts.slice(1).join('/') };
  if (parts[0] === 'library') return { name: 'library' };
  return { name: 'home' };
}
let lastKey = '';
function render() {
  const r = route();
  const app = document.getElementById('app');
  let h;
  if (r.name === 'subject') h = viewSubject(r.arg);
  else if (r.name === 'exam') h = viewExam(r.arg);
  else if (r.name === 'material') h = viewMaterial(r.arg);
  else if (r.name === 'search') h = viewSearch(r.arg);
  else if (r.name === 'library') h = viewLibrary();
  else h = viewHome();
  app.innerHTML = h;
  document.documentElement.lang = lang;
  const q = document.getElementById('q');
  q.placeholder = t('searchPh');
  q.setAttribute('aria-label', t('searchPh'));
  if (r.name === 'search') { if (document.activeElement !== q) q.value = r.arg; } else if (document.activeElement !== q) q.value = '';
  document.querySelectorAll('[data-lang]').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.lang === lang)));
  document.getElementById('foot').textContent = t('built', DATA.built);
  const nav = document.getElementById('navlib');
  nav.textContent = t('library');
  nav.classList.toggle('on', r.name === 'library');
  const key = r.name + ':' + (r.arg || '');
  if (key !== lastKey && r.name !== 'search') window.scrollTo(0, 0);
  lastKey = key;
}
window.addEventListener('hashchange', render);

let beforeSearch = '#/';
document.getElementById('q').addEventListener('input', e => {
  const v = e.target.value;
  if (route().name !== 'search') beforeSearch = location.hash || '#/';
  const target = v.trim() ? '#/search/' + encodeURIComponent(v) : beforeSearch;
  if (route().name === 'search') { history.replaceState(null, '', target); render(); } else location.hash = target;
});
document.addEventListener('change', e => {
  const s = e.target.closest('[data-lib]');
  if (s) { store.set('lib' + s.dataset.lib, s.value); render(); }
});
document.addEventListener('click', e => {
  const langBtn = e.target.closest('[data-lang]');
  if (langBtn) { lang = langBtn.dataset.lang; store.set('lang', lang); render(); return; }
  const p = e.target.closest('[data-print]');
  if (p) { if (fillPrint(p.dataset.print)) { printArmed = true; window.print(); } return; }
  if (e.target.closest('[data-toggle-next]')) { store.set('nextAll', store.get('nextAll') === '1' ? '0' : '1'); render(); return; }
  const jump = e.target.closest('[data-jump]');
  if (jump) {
    const el = document.getElementById(jump.dataset.jump);
    if (el) { e.preventDefault(); el.scrollIntoView({ behavior: 'smooth', block: 'start' }); }
  }
});
render();
})();
</script>
</body>
</html>
"""
