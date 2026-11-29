"""Study Hub: turns the Markdown summaries into illustrated A4 PDFs.

The Markdown files stay the source (lint, register, quiz and search use them).
This module builds one HTML page per document (inline CSS, inline SVG drawings,
a small script that lays the content out on A4 pages) and prints it to PDF with
the macOS WebKit engine (htmltopdf.swift, compiled on first use, no installs).

Illustrations:
- automatic: text diagrams in code blocks become drawn flow charts, the
  Connections section becomes a link map, key terms a glossary, the exam check
  question cards, every section gets an icon, every subject its colour and icon;
- topic figures: subjects/<slug>/figures.json, keyed by the summary file name
  (or "MASTER" / "EXAM"), list of figures (types: plot, bars, ranges, matrix,
  pyramid, cycle, flow, orbitals, gantt, compare, svg). See FIGURE_HELP.

PDF library (sorted for Finder and the dashboard):
  _study-hub/pdf/<NN Subject>/<NN Label - Title (date)>.pdf      English
  _study-hub/pdf/<NN Subject>/Deutsch/<...>.pdf                  German
  plus 00 Overview, 98 Exam sheet and 99 All paper versions (to print) per subject.
  _study-hub/pdf/index.json records what was rendered (hashes, paths, pages).
"""
import datetime
import hashlib
import html
import json
import math
import os
import re
import shutil
import subprocess
import sys

import logging

import dashboard

logging.getLogger("pypdf").setLevel(logging.ERROR)  # WebKit PDFs trigger harmless xref warnings

TEMPLATE_VERSION = "2026-11-25.8"
PLOT_N = [0]  # counter for unique clip-path ids of plots

FIGURE_HELP = """figures.json: {"<summary file name without .md>": [figure, ...], "MASTER": [...], "EXAM": [...]}
Every figure: "type", optional "title", "caption" (string or {"en": ..., "de": ...}), "place": "A" (try page 1) or "B" (details, default),
          "id": "name" to place it in the study sheet with a line {{fig:name}} (or small, inside a table cell).
fit:      "panels": [{"title": .., "hole": [lo, hi], "shaft": [lo, hi], "hole_label": "H7", "shaft_label": "f6", "zero": "Ø30",
          "arrows": true, "values": true, "note": "① max. clearance = ..", "color": "#15803d"}], "unit": "µm", "mini": true, "grid": 10
plot:     "x": [a, b], optional "y": [c, d], "functions": [{"f": "x**2*exp(-x**2)", "label": "f"}], "points": [{"x":1,"y":0.37,"label":"max"}],
          "vlines"/"hlines": [{"at": 0, "label": ".."}], "bands": [{"from": a, "to": b, "label": ".."}], "pi_ticks": true, "xlabel", "ylabel", "height"
bars:     "items": [{"label": "Li", "value": 5.4}], "unit": "eV", "highlight": ["N"], "horizontal": false
ranges:   "items": [{"label": "H8", "lo": 0, "hi": 33, "kind": "hole"|"shaft"}], "unit": "µm", "zero": "Ø30"
matrix:   "cells": [["top left", "top right"], ["bottom left", "bottom right"]], "xlabel", "ylabel", "xticks": [..], "yticks": [..]
pyramid:  "levels": ["top", ..., "bottom"]
cycle:    "steps": ["Plan", "Do", "Check", "Act"], "center": ".."
flow:     "nodes": ["A", "B", "C"], "notes": ["", "..", ""], "vertical": false
orbitals: "rows": [{"label": "C", "config": [["1s", 2], ["2s", 2], ["2p", 2]]}]
gantt:    "tasks": [{"label": "A", "start": 0, "dur": 3, "critical": true}], "unit": "days"
star:     "center": "..", "items": [top, right, bottom, left]
compare:  "columns": [{"title": "..", "items": ["..", ".."]}]
svg:      "svg": "<svg viewBox=...>...</svg>"
"""

# ---------------------------------------------------------------- look

PALETTE = {
    "ibm": ("#1f4e8c", "#e9f0fb"),
    "mathematics": ("#5b3fa3", "#f1ecfb"),
    "chemistry": ("#0f7b6c", "#e2f4f0"),
    "material-science": ("#b5541c", "#fbeee5"),
    "techdraw-cad": ("#2b6c8e", "#e4f1f7"),
    "project-management": ("#8a2f6b", "#f8e9f3"),
    "time-management": ("#9a7500", "#fbf4da"),
    "business-english": ("#bf3a2b", "#fbe9e6"),
}
EXTRA_PALETTE = [("#2f6f4f", "#e6f3ec"), ("#6b4f2a", "#f5eee4"), ("#3b4a9c", "#e9ecfa"), ("#9c3b6b", "#f9e8f1")]
SECOND = ["#e07b39", "#2f9e6e", "#c2410c", "#0e7490", "#7c3aed"]

ICON = {
    # subjects (24x24, stroke)
    "ibm": '<path d="M3 21h18M5 21V11h3v10M10.5 21V6h3v15M16 21v-7h3v7"/><path d="M4 8l5-4 4 3 7-5"/>',
    "mathematics": '<path d="M3 21h18M3 21V3"/><path d="M4 18c3 0 4-11 8-11s5 9 8 9"/>',
    "chemistry": '<path d="M9 3h6M10 3v6l-5.5 9.5A2 2 0 0 0 6.2 21h11.6a2 2 0 0 0 1.7-2.5L14 9V3"/><path d="M7.5 15h9"/>',
    "material-science": '<path d="M12 2l8.5 5v10L12 22l-8.5-5V7z"/><path d="M12 12l8.5-5M12 12v10M12 12L3.5 7"/>',
    "techdraw-cad": '<path d="M3 21h18L3 3z"/><path d="M7 17h5v-5"/><path d="M15 6l3 3"/>',
    "project-management": '<path d="M4 5h7M8 10h9M12 15h8M3 20h18"/><path d="M3 3v17"/>',
    "time-management": '<circle cx="12" cy="13" r="8"/><path d="M12 9v4l3 2M9 2h6"/>',
    "business-english": '<path d="M4 4h16v11H10l-5 4v-4H4z"/><path d="M8 8h8M8 11h5"/>',
    "default": '<path d="M5 3h11l3 3v15H5z"/><path d="M8 9h8M8 13h8M8 17h5"/>',
    # sections
    "core": '<path d="M9 18h6M10 21h4"/><path d="M12 3a6 6 0 0 0-3.8 10.6c.7.6 1 1.4 1 2.4h5.6c0-1 .3-1.8 1-2.4A6 6 0 0 0 12 3z"/>',
    "terms": '<path d="M4 5a2 2 0 0 1 2-2h13v15H6a2 2 0 0 0-2 2z"/><path d="M4 20a2 2 0 0 0 2 1h13v-3"/><path d="M9 7h6"/>',
    "methods": '<path d="M14.7 6.3a4 4 0 0 0-5.4 5.4L3 18l3 3 6.3-6.3a4 4 0 0 0 5.4-5.4l-2.6 2.6-2.4-.6-.6-2.4z"/>',
    "models": '<rect x="3" y="3" width="7" height="6" rx="1"/><rect x="14" y="15" width="7" height="6" rx="1"/><path d="M6.5 9v5.5a2 2 0 0 0 2 2H14"/>',
    "approach": '<path d="M4 6h2M4 12h2M4 18h2"/><path d="M9 6h11M9 12h11M9 18h11"/>',
    "conn": '<path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1"/><path d="M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1"/>',
    "exam": '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/><circle cx="12" cy="12" r="1.2"/>',
    "examples": '<path d="M13 2L4 14h7l-1 8 9-12h-7z"/>',
    "explain": '<circle cx="12" cy="12" r="9"/><path d="M12 11v6M12 7.5v.5"/>',
    "where": '<path d="M6 3h12v18l-6-4-6 4z"/>',
    "unclear": '<circle cx="12" cy="12" r="9"/><path d="M9.5 9.5a2.5 2.5 0 1 1 3.5 2.3c-.7.3-1 .8-1 1.5v.7M12 17v.5"/>',
    "worked": '<path d="M4 20h4L19 9l-4-4L4 16z"/><path d="M13.5 6.5l4 4"/>',
    "mistakes": '<path d="M12 3l9.5 17h-19z"/><path d="M12 10v4M12 17v.5"/>',
    "source": '<path d="M6 2h9l4 4v16H6z"/><path d="M15 2v4h4"/>',
    "big": '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18"/>',
    "map": '<path d="M3 6l6-2 6 2 6-2v14l-6 2-6-2-6 2z"/><path d="M9 4v14M15 6v14"/>',
    "topics": '<path d="M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z"/>',
    "questions": '<path d="M4 5h16v11H9l-5 4z"/><path d="M10 9a2 2 0 1 1 2.6 1.9c-.4.2-.6.5-.6 1v.3"/>',
    "figures": '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 16l5-5 4 4 3-3 6 6"/><circle cx="16" cy="8.5" r="1.5"/>',
    "check": '<circle cx="12" cy="12" r="9"/><path d="M8 12.5l2.8 2.8L16.5 9"/>',
    "info": '<circle cx="12" cy="12" r="9"/><path d="M12 11v6M12 7.5v.5"/>',
    "key": '<circle cx="8" cy="15" r="4"/><path d="M11 12l9-9M17 6l3 3M15 8l2 2"/>',
    "sheet": '<path d="M6 2h9l4 4v16H6z"/><path d="M15 2v4h4M9 11h7M9 15h7M9 19h4"/>',
    "generic": '<path d="M5 5h14M5 12h14M5 19h9"/>',
}

SECTION_KEYS = {
    "core idea": "core", "kernidee": "core",
    "key terms": "terms", "schlüsselbegriffe": "terms", "schluesselbegriffe": "terms",
    "methods needed": "methods", "benötigte methoden": "methods",
    "models / frameworks / formulas": "models", "modelle / frameworks / formeln": "models",
    "solution approach": "approach", "lösungsansatz": "approach",
    "connections": "conn", "verbindungen": "conn",
    "exam check": "exam", "prüfungscheck": "exam",
    "examples from the lecture": "examples", "beispiele aus der vorlesung": "examples",
    "longer explanations": "explain", "längere erklärungen": "explain",
    "where to find it": "where", "fundstellen": "where",
    "unclear": "unclear", "unklar": "unclear",
    "worked steps": "worked", "ausgearbeitete schritte": "worked", "worked tasks": "worked", "ausgearbeitete aufgaben": "worked",
    "typical mistakes": "mistakes", "typische fehler": "mistakes",
    "big picture": "big", "das große bild": "big", "map": "map", "landkarte": "map", "topics": "topics", "themen": "topics",
    "models and formulas at a glance": "models", "modelle und formeln auf einen blick": "models",
    "open questions": "unclear", "offene fragen": "unclear",
    "must-know terms": "terms", "models, frameworks, formulas": "models", "how the topics connect": "conn",
    "typical tasks and how to solve them": "approach", "traps": "mistakes",
}

LABELS = {
    "en": {"paper": "Paper version · copy this page by hand", "paper2": "Paper version · continued",
           "details": "Details · for looking things up", "overview": "Overview of the whole subject",
           "examA": "Exam sheet · paper version", "examB": "Likely exam questions", "page": "Page",
           "builds": "Builds on", "leads": "Needed for", "related": "Linked to", "figures": "Illustrations",
           "overview_file": "Overview", "exam_file": "Exam sheet", "all_file": "All paper versions (to print)",
           "sheet": "Study sheet", "lang_folder": None},
    "de": {"paper": "Papierversion · diese Seite abschreiben", "paper2": "Papierversion · Fortsetzung",
           "details": "Details · zum Nachschlagen", "overview": "Überblick über das ganze Fach",
           "examA": "Prüfungsblatt · Papierversion", "examB": "Wahrscheinliche Prüfungsfragen", "page": "Seite",
           "builds": "Baut auf", "leads": "Nötig für", "related": "Verbunden mit", "figures": "Abbildungen",
           "overview_file": "Überblick", "exam_file": "Prüfungsblatt", "all_file": "Alle Papierversionen (zum Drucken)",
           "sheet": "Lernblatt", "lang_folder": "Deutsch"},
}

# what the document being built can reach: its figures by id, language and colours (set by summary_doc / subject_doc)
CTX = {"lang": "en", "acc": "#1f4e8c", "tint": "#e9f0fb", "figs": {}, "used": set()}


def deep(col, f=0.72):
    """A darker shade of the subject colour, for headings and table headers."""
    h = col.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return "#%02x%02x%02x" % (int(r * f), int(g * f), int(b * f))


def colours(cfg, slug):
    if slug in PALETTE:
        return PALETTE[slug]
    slugs = [s["slug"] for s in cfg["subjects"]]
    i = slugs.index(slug) if slug in slugs else 0
    return EXTRA_PALETTE[i % len(EXTRA_PALETTE)]


def icon(name, size="1em", stroke="currentColor", width=1.9):
    body = ICON.get(name) or ICON["generic"]
    return ('<svg class="ic" viewBox="0 0 24 24" width="%s" height="%s" fill="none" stroke="%s" stroke-width="%s" '
            'stroke-linecap="round" stroke-linejoin="round">%s</svg>' % (size, size, stroke, width, body))


def tx(v, lang):
    if isinstance(v, dict):
        return v.get(lang) or v.get("en") or v.get("de") or ""
    return v or ""


def esc(s):
    return html.escape(str(s), quote=True)


def inline(text):
    out = dashboard.inline(text)
    out = out.replace("[extra]", '<span class="xtra">extra</span>')
    return out


# ---------------------------------------------------------------- Markdown blocks

HEAD_RE = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
LIST_RE = re.compile(r"^(\s*)([-*+]|\d+[.)])\s+(.*)$")
HR_RE = re.compile(r"^\s*([-*_])(?:\s*\1){2,}\s*$")


def cells(line):
    line = line.strip()
    if line.startswith("|"):
        line = line[1:]
    if line.endswith("|"):
        line = line[:-1]
    return [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", line)]  # \| = a literal bar inside a cell


def parse_list(lines, i):
    """Two levels are enough for the hub's summaries."""
    items = []
    first = LIST_RE.match(lines[i])
    base = len(first.group(1))
    ordered = first.group(2)[0].isdigit()
    start = int(re.match(r"\d+", first.group(2)).group(0)) if ordered else 1
    n = len(lines)
    while i < n:
        line = lines[i]
        if not line.strip():
            # a blank line ends the list unless the next line continues it
            if i + 1 < n and LIST_RE.match(lines[i + 1]) and len(LIST_RE.match(lines[i + 1]).group(1)) >= base:
                i += 1
                continue
            break
        m = LIST_RE.match(line)
        if m:
            ind = len(m.group(1))
            if ind <= base + 1:
                if items and (m.group(2)[0].isdigit()) != ordered:
                    break
                items.append({"text": m.group(3), "sub": []})
            else:
                if not items:
                    items.append({"text": "", "sub": []})
                items[-1]["sub"].append({"text": m.group(3), "ordered": m.group(2)[0].isdigit()})
            i += 1
            continue
        if line.startswith((" ", "\t")) and items and not line.strip().startswith(("```", "|", "#")):
            target = items[-1]["sub"][-1] if items[-1]["sub"] else items[-1]
            target["text"] += " " + line.strip()
            i += 1
            continue
        break
    return {"t": "list", "ordered": ordered, "start": start, "items": items}, i


CALLOUT_RE = re.compile(r"^\[!(\w+)\]\s*(.*)$")
FIGLINE_RE = re.compile(r"^\{\{fig:([\w.-]+)\}\}$")
FIGREF_RE = re.compile(r"\{\{fig:([\w.-]+)\}\}")


def aligns(sep):
    out = []
    for c in cells(sep):
        c = c.strip()
        out.append("center" if c.startswith(":") and c.endswith(":") else "right" if c.endswith(":") else "")
    return out


def parse_blocks(md):
    """Markdown subset of the hub, plus the study-sheet blocks:
    > [!kind] Title   callout (info, trap, check, exam, key, note) with the following '>' lines as its body
    :::cols [55] / :::next / :::end   two (or more) columns side by side
    {{fig:id}}        a figure from figures.json, on its own line (or small, inside a table cell)
    ```calc           calculation lines in monospace, the result after the last ' = ' in bold"""
    lines = (md or "").replace("\r\n", "\n").split("\n")
    blocks, i, n = [], 0, len(lines)
    while i < n:
        line = lines[i]
        s = line.strip()
        if not s:
            i += 1
            continue
        if s.startswith(":::cols"):
            ratio, cols, cur, j = s[7:].strip(), [], [], i + 1
            while j < n and not lines[j].strip().startswith(":::end"):
                if lines[j].strip().startswith(":::next"):
                    cols.append(cur)
                    cur = []
                else:
                    cur.append(lines[j])
                j += 1
            cols.append(cur)
            blocks.append({"t": "cols", "ratio": ratio, "cols": [parse_blocks("\n".join(c)) for c in cols]})
            i = j + 1
            continue
        if s.startswith(":::"):
            i += 1
            continue
        if s.startswith(">"):
            q = []
            while i < n and lines[i].strip().startswith(">"):
                q.append(re.sub(r"^\s*>\s?", "", lines[i]))
                i += 1
            kind, title = "note", ""
            m = CALLOUT_RE.match(q[0].strip()) if q else None
            if m:
                kind, title, q = m.group(1).lower(), m.group(2).strip(), q[1:]
            blocks.append({"t": "callout", "kind": kind, "title": title, "blocks": parse_blocks("\n".join(q))})
            continue
        if s.startswith("```"):
            lang, j, code = s[3:].strip().lower(), i + 1, []
            while j < n and not lines[j].strip().startswith("```"):
                code.append(lines[j].rstrip())
                j += 1
            blocks.append({"t": "code", "lang": lang, "lines": code})
            i = j + 1
            continue
        m = FIGLINE_RE.match(s)
        if m:
            blocks.append({"t": "figref", "id": m.group(1)})
            i += 1
            continue
        m = HEAD_RE.match(line)
        if m:
            blocks.append({"t": "h", "level": len(m.group(1)), "text": m.group(2)})
            i += 1
            continue
        if s.startswith("|") and i + 1 < n and dashboard.TABLE_SEP_RE.match(lines[i + 1]):
            head = cells(line)
            rows, j = [], i + 2
            while j < n and lines[j].strip().startswith("|"):
                rows.append(cells(lines[j]))
                j += 1
            blocks.append({"t": "table", "head": head, "rows": rows, "align": aligns(lines[i + 1])})
            i = j
            continue
        if HR_RE.match(line):
            i += 1
            continue
        if LIST_RE.match(line):
            block, i = parse_list(lines, i)
            blocks.append(block)
            continue
        para = []
        while i < n and lines[i].strip():
            t = lines[i]
            if para and (HEAD_RE.match(t) or LIST_RE.match(t) or t.strip().startswith(("```", "|", ">", ":::", "{{fig:"))):
                break
            para.append(t.strip())
            i += 1
        blocks.append({"t": "p", "text": " ".join(para)})
    return blocks


# ---------------------------------------------------------------- drawn text diagrams

GAP_RE = re.compile(r"\s{3,}")
FORMULA_RE = re.compile(r"[=≈≠≤≥⇒⇔<>∫Σ√]")
RIGHT = ('<svg class="ar" viewBox="0 0 22 12"><path d="M1 6h17" stroke="currentColor" stroke-width="1.8" fill="none" stroke-linecap="round"/>'
         '<path d="M14 1.5L20.5 6 14 10.5z" fill="currentColor"/></svg>')
LEFT = RIGHT.replace('class="ar"', 'class="ar left"')
DOWN = ('<svg class="ad" viewBox="0 0 12 20"><path d="M6 1v14" stroke="currentColor" stroke-width="1.8" fill="none" stroke-linecap="round"/>'
        '<path d="M1.5 12L6 19l4.5-7z" fill="currentColor"/></svg>')


def split_arrows(s):
    """[text, arrow, text, arrow, ...]: arrows inside brackets stay text ('L → γ (stable: L → γ)')."""
    tokens, depth, cur = [], 0, ""
    for ch in s:
        if ch in "([":
            depth += 1
        elif ch in ")]":
            depth = max(0, depth - 1)
        if ch in "→←" and depth == 0:
            tokens += [cur.strip(), ch]
            cur = ""
        else:
            cur += ch
    tokens.append(cur.strip())
    return tokens


def chain_html(seg, highlight_first=True):
    h, first = "", True
    for i, tok in enumerate(split_arrows(seg)):
        if i % 2:
            h += '<span class="arw">%s</span>' % (RIGHT if tok == "→" else LEFT)
        elif tok:
            h += '<span class="node%s">%s</span>' % (" n0" if first and i == 0 and highlight_first else "", inline(tok))
            first = False
    return h


def row_html(s, pad):
    """One line of a text diagram: columns separated by 3+ spaces; a short first column is a badge, a short last one a tag."""
    segs = [p for p in GAP_RE.split(s.strip()) if p]
    badge = segs.pop(0) if len(segs) > 1 and len(segs[0]) <= 6 and "→" not in segs[0] else None
    tag = segs.pop() if len(segs) > 1 and len(segs[-1]) <= 8 and "→" not in segs[-1] else None
    h = '<div class="frow"%s>' % pad
    if badge:
        h += '<span class="bdg">%s</span>' % inline(badge)
    for i, seg in enumerate(segs):
        if i:
            h += '<span class="fsep"></span>'
        if seg.startswith("(") and seg.endswith(")"):
            h += '<span class="fnote">%s</span>' % inline(seg)
        elif "→" in seg or "←" in seg:
            h += chain_html(seg, i == 0)
        else:
            h += '<span class="node%s">%s</span>' % (" n0" if i == 0 else "", inline(seg))
    if tag:
        h += '<span class="tag">%s</span>' % inline(tag)
    return h + "</div>"


def flow_html(lines):
    rows = []
    content = [l for l in lines if l.strip()]
    if not content:
        return ""
    base = min(len(l) - len(l.lstrip(" ")) for l in content)
    arrows = any("→" in l or "←" in l or l.strip()[:1] in "↓↑" for l in content)
    for raw in lines:
        if not raw.strip():
            rows.append('<div class="fgap"></div>')
            continue
        ind = len(raw) - len(raw.lstrip(" ")) - base
        pad = ' style="margin-left:%.1fmm"' % (min(ind, 40) * 1.15) if ind > 0 else ""
        s = raw.strip()
        if s[0] in "↓↑":
            label = s[1:].strip()
            arrow = DOWN if s[0] == "↓" else DOWN.replace('class="ad"', 'class="ad up"')
            rows.append('<div class="fdown" style="margin-left:%.1fmm">%s%s</div>' % (
                3 + min(ind, 40) * 1.15, arrow, ('<span class="fnote">%s</span>' % inline(label)) if label else ""))
            continue
        if "→" not in s and "←" not in s and FORMULA_RE.search(s) and not s.endswith(":"):
            segs = [p for p in GAP_RE.split(s) if p]
            note = "".join('<span class="fnote">%s</span>' % inline(p) for p in segs[1:])
            rows.append('<div class="frow"%s><span class="formula">%s</span>%s</div>' % (pad, inline(segs[0]), note))
        elif "→" in s or "←" in s or arrows:
            rows.append(row_html(s, pad))
        else:
            rows.append('<div class="frow"%s><span class="ftext">%s</span></div>' % (pad, inline(s)))
    kind = "flow" if arrows else "formulas"
    return '<div class="%s">%s</div>' % (kind, "".join(rows))


# ---------------------------------------------------------------- generic blocks -> HTML

def list_html(b, cls="l"):
    tag = "ol" if b["ordered"] else "ul"
    start = ' start="%d"' % b["start"] if b["ordered"] and b["start"] != 1 else ""
    out = ['<%s class="%s"%s>' % (tag, cls, start)]
    for it in b["items"]:
        sub = ""
        if it["sub"]:
            stag = "ol" if it["sub"][0]["ordered"] else "ul"
            sub = "<%s class=\"l2\">%s</%s>" % (stag, "".join("<li>%s</li>" % inline(x["text"]) for x in it["sub"]), stag)
        out.append("<li>%s%s</li>" % (inline(it["text"]), sub))
    out.append("</%s>" % tag)
    return "".join(out)


def mini_figure(fid):
    f = CTX["figs"].get(fid)
    if not f:
        return ""
    CTX["used"].add(fid)
    body = figure_body(f, CTX["lang"], CTX["acc"], CTX["tint"], mini=True)
    return '<span class="minifig">%s</span>' % body if body else ""


def rich_inline(text):
    """inline() plus {{fig:id}} as a small figure (for table cells)."""
    refs = []

    def keep(m):
        refs.append(m.group(1))
        return "%d" % (len(refs) - 1)

    out = inline(FIGREF_RE.sub(keep, text))
    return re.sub("(\\d+)", lambda m: mini_figure(refs[int(m.group(1))]), out)


def table_html(b):
    al = b.get("align") or []

    def st(k):
        a = al[k] if k < len(al) else ""
        return ' style="text-align:%s"' % a if a else ""

    head = b["head"]
    h = '<table class="t">'
    if any(c.strip() for c in head):
        h += "<thead><tr>%s</tr></thead>" % "".join("<th%s>%s</th>" % (st(k), rich_inline(c)) for k, c in enumerate(head))
    h += "<tbody>"
    for r in b["rows"]:
        h += "<tr>%s</tr>" % "".join("<td%s>%s</td>" % (st(k), rich_inline(c)) for k, c in enumerate(r))
    return h + "</tbody></table>"


CO_ICON = {"info": "info", "trap": "mistakes", "check": "check", "exam": "exam", "key": "key", "note": "info"}


def callout_html(b):
    kind = b["kind"] if b["kind"] in CO_ICON else "note"
    head = ('<div class="chead">%s<span>%s</span></div>' % (icon(CO_ICON[kind], "3.8mm"), inline(b["title"]))) if b["title"] else ""
    return '<div class="co co-%s split">%s<div class="cbody">%s</div></div>' % (
        kind, head, "".join(block_html(x) for x in b["blocks"]))


def cols_html(b):
    n = len(b["cols"])
    m = re.match(r"^(\d{2})$", b.get("ratio") or "")
    tmpl = "%sfr %sfr" % (m.group(1), 100 - int(m.group(1))) if m and n == 2 else " ".join(["1fr"] * n)
    return '<div class="cols" style="grid-template-columns:%s">%s</div>' % (
        tmpl, "".join('<div class="col">%s</div>' % "".join(block_html(x) for x in c) for c in b["cols"]))


def calc_html(lines):
    out = []
    for raw in lines:
        s = raw.rstrip()
        if not s.strip():
            out.append('<div class="cgap"></div>')
        elif s.strip().startswith("#"):
            out.append('<div class="cm">%s</div>' % inline(s.strip()[1:].strip()))
        else:
            k = s.rfind(" = ")
            out.append('<div class="cl">%s</div>' % (("%s = <b>%s</b>" % (inline(s[:k]), inline(s[k + 3:]))) if k > 0 else inline(s)))
    return '<div class="calc">%s</div>' % "".join(out)


def figref_html(fid):
    f = CTX["figs"].get(fid)
    if not f:
        return ""
    CTX["used"].add(fid)
    return figure_html(dict(f, place="B"), CTX["lang"], CTX["acc"], CTX["tint"], inline_fig=True)


def block_html(b):
    t = b["t"]
    if t == "list":
        return list_html(b)
    if t == "table":
        return table_html(b)
    if t == "code":
        return calc_html(b["lines"]) if b.get("lang") == "calc" else flow_html(b["lines"])
    if t == "p":
        return "<p>%s</p>" % inline(b["text"])
    if t == "h":
        lvl = min(max(b["level"], 2), 4)
        return "<h%d>%s</h%d>" % (lvl, inline(b["text"]), lvl)
    if t == "callout":
        return callout_html(b)
    if t == "cols":
        return cols_html(b)
    if t == "figref":
        return figref_html(b["id"])
    return ""


def term_rows(items):
    rows = []
    for it in items:
        text = it["text"]
        m = re.match(r"^(.{1,80}?)\s+=\s+(.*)$", text)
        if m:
            rows.append('<div class="trm"><b>%s</b><span>%s</span></div>' % (inline(m.group(1)), inline(m.group(2))))
        else:
            rows.append('<div class="trm one"><span>%s</span></div>' % inline(text))
        for sub in it["sub"]:
            rows.append('<div class="trm one sub"><span>%s</span></div>' % inline(sub["text"]))
    return rows


def connection_html(items, lang, me):
    L = LABELS[lang]
    left, right, rel = [], [], []
    for it in items:
        s = it["text"].strip()
        low = s.lower()
        m = re.match(r"^(builds on|baut auf)\s+(.*)$", s, re.I)
        if m:
            txt = m.group(2)
            if low.startswith("baut auf"):
                txt = re.sub(r"\s+auf(?=\s*(\(|$|;|,))", "", txt).strip()
            left.append(txt)
            continue
        m = re.match(r"^(needed for|nötig für|noetig fuer|gebraucht für|wichtig für|prepares|bereitet)\s+(.*)$", s, re.I)
        if m:
            txt = m.group(2)
            if m.group(1).lower() in ("prepares", "bereitet"):
                txt = m.group(0)
            right.append(txt)
            continue
        rel.append(s)
    out = []
    if left or right:
        h = '<div class="conn">'
        h += '<div class="ccol">%s%s</div>' % (
            ('<div class="ctl">%s</div>' % esc(L["builds"])) if left else "",
            "".join('<div class="ccard">%s</div>' % inline(x) for x in left))
        h += '<div class="cmid">%s<div class="me">%s</div>%s</div>' % (RIGHT if left else "", esc(me), RIGHT if right else "")
        h += '<div class="ccol">%s%s</div>' % (
            ('<div class="ctl">%s</div>' % esc(L["leads"])) if right else "",
            "".join('<div class="ccard">%s</div>' % inline(x) for x in right))
        out.append(h + "</div>")
    if rel:
        out.append('<div class="rel">%s</div>' % "".join(
            '<div class="rcard">%s<span>%s</span></div>' % (icon("conn", "3.2mm"), inline(x)) for x in rel))
    return out


def exam_html(b):
    items = b["items"] if b["t"] == "list" else []
    out = '<ol class="exq">'
    for it in items:
        out += '<li><span class="q">%s</span><span class="box"></span></li>' % inline(it["text"])
    return out + "</ol>"


def section_key(text):
    k = re.sub(r"\s+", " ", text.strip().lower())
    k = re.sub(r"^\d+\.\s*", "", k)
    if k in SECTION_KEYS:
        return SECTION_KEYS[k]
    for name, key in SECTION_KEYS.items():
        if k.startswith(name):
            return key
    return "generic"


def sections(blocks):
    """[(heading_text or None, level, [blocks])] split at level-2 headings."""
    out = [(None, 0, [])]
    for b in blocks:
        if b["t"] == "h" and b["level"] <= 2:
            out.append((b["text"], b["level"], []))
        else:
            out[-1][2].append(b)
    return [s for s in out if s[0] is not None or s[2]]


def part_a_elements(blocks, lang, me):
    """Top-level elements of the paper version (title line handled by the header)."""
    els = []
    for head, lvl, body in sections(blocks):
        if head is None:
            for b in body:
                if b["t"] == "p" and re.fullmatch(r"\*\*.+\*\*", b["text"].strip()):
                    continue
                els.append(block_html(b))
            continue
        key = section_key(head)
        els.append('<h2 class="sec s-%s">%s<span>%s</span></h2>' % (key, icon(key, "4.2mm"), inline(head)))
        if key == "core":
            txt = []
            for b in body:
                if b["t"] == "list":
                    txt += ["<p>%s</p>" % inline(it["text"]) for it in b["items"]]
                elif b["t"] == "p":
                    txt.append("<p>%s</p>" % inline(b["text"]))
                else:
                    txt.append(block_html(b))
            els.append('<div class="callout">%s</div>' % "".join(txt))
        elif key in ("terms", "methods"):
            for b in body:
                if b["t"] == "list":
                    els.append('<div class="terms">%s</div>' % "".join(term_rows(b["items"])))
                else:
                    els.append(block_html(b))
        elif key == "conn":
            items = [it for b in body if b["t"] == "list" for it in b["items"]]
            els += connection_html(items, lang, me)
            els += [block_html(b) for b in body if b["t"] != "list"]
        elif key == "exam":
            for b in body:
                els.append(exam_html(b) if b["t"] == "list" else block_html(b))
        else:
            els += [block_html(b) for b in body]
    return [e for e in els if e]


SRC_RE = re.compile(r"^(Sources?|Quellen?)\b[^:]{0,80}:")
NUMHEAD_RE = re.compile(r"^(\d{1,2})[.)]\s+(.*)$")
STEP_RE = re.compile(r"^\((\d{1,2})\)\s+(.*)$")


def card_html(num, title, inner):
    return ('<div class="card step split"><div class="chead"><span class="num">%s</span><span class="ct">%s</span></div>'
            '<div class="cbody">%s</div></div>' % (esc(num), inline(title), "".join(block_html(b) for b in inner)))


def sheethead_html(head, lead):
    return ('<div class="sheethead"><div class="kick">%s<span>%s</span></div><h1>%s</h1>%s</div>' % (
        icon("sheet", "3.6mm"), esc(head["kicker"]), esc(head["title"]),
        "".join('<p class="lead">%s</p>' % inline(b["text"]) for b in lead)))


def part_b_elements(blocks, lang, head=None):
    """The study sheet (PART B of a summary), also MASTER and the questions of EXAM.
    '## 1. Title' = numbered section, '### (1) Title' = step card with a red number, '## Where to find it' and
    '## Unclear' end the sheet in small print. head = {"kicker", "title"} puts a title block (with the lead) first."""
    els, i, n = [], 0, len(blocks)
    lead = []
    while i < n and blocks[i]["t"] == "p" and not SRC_RE.match(blocks[i]["text"]):
        lead.append(blocks[i])
        i += 1
    if head:
        els.append(sheethead_html(head, lead))
    else:
        els += [block_html(b) for b in lead]
    key = None
    while i < n:
        b = blocks[i]
        if b["t"] == "h" and b["level"] <= 2:
            m = NUMHEAD_RE.match(b["text"])
            if m:
                key = "num"
                els.append('<h2 class="num"><span class="n">%s.</span><span>%s</span></h2>' % (m.group(1), inline(m.group(2))))
            else:
                key = section_key(b["text"])
                minor = key in ("where", "unclear")
                els.append('<h2 class="secb%s s-%s">%s<span>%s</span></h2>' % (
                    " minor" if minor else "", key, icon(key, "3.6mm" if minor else "3.8mm"), inline(b["text"])))
            i += 1
            continue
        if b["t"] == "h" and b["level"] == 3 and STEP_RE.match(b["text"]):
            m = STEP_RE.match(b["text"])
            j, inner = i + 1, []
            while j < n and not (blocks[j]["t"] == "h" and blocks[j]["level"] <= 3):
                inner.append(blocks[j])
                j += 1
            els.append(card_html(m.group(1), m.group(2), inner))
            i = j
            continue
        if b["t"] == "p" and SRC_RE.match(b["text"]):
            els.append('<div class="srcnote">%s<span>%s</span></div>' % (icon("source", "3.6mm"), inline(b["text"])))
        elif key == "terms" and b["t"] == "list":
            els.append('<div class="terms">%s</div>' % "".join(term_rows(b["items"])))
        elif key == "unclear" and b["t"] == "list":
            els.append(list_html(b, "l unclear minor"))
        elif key == "where" and b["t"] == "list":
            els.append(list_html(b, "l minor"))
        elif key == "mistakes" and b["t"] == "list":
            els.append(list_html(b, "l mistakes"))
        else:
            els.append(block_html(b))
        i += 1
    return [e for e in els if e]


# ---------------------------------------------------------------- topic figures (SVG)

CUR_LANG = ["en"]


def _f(v):
    if v and (abs(v) >= 1e6 or abs(v) < 1e-3):
        s = "%.3g" % v
    else:
        s = ("%.2f" % v).rstrip("0").rstrip(".")
    if CUR_LANG[0] == "de":
        s = s.replace(".", ",")
    return s.replace("-", "−")


def nice_ticks(lo, hi, n=6):
    span = hi - lo
    if span <= 0:
        return [lo]
    raw = span / max(n, 1)
    mag = 10 ** math.floor(math.log10(raw))
    for m in (1, 2, 2.5, 5, 10):
        step = m * mag
        if span / step <= n:
            break
    start = math.ceil(lo / step) * step
    ticks = []
    v = start
    while v <= hi + step * 1e-9:
        ticks.append(round(v, 10))
        v += step
    return ticks


def wrap(text, maxch):
    words, lines, cur = str(text).split(), [], ""
    for w in words:
        if cur and len(cur) + 1 + len(w) > maxch:
            lines.append(cur)
            cur = w
        else:
            cur = (cur + " " + w).strip()
    if cur:
        lines.append(cur)
    return lines or [""]


def svg_text(x, y, text, size=12, anchor="middle", maxch=None, fill="#1d2433", weight="400", lh=1.18, halo=False):
    lines = wrap(text, maxch) if maxch else [str(text)]
    y0 = y - (len(lines) - 1) * size * lh / 2
    extra = ' stroke="#fff" stroke-width="3.4" paint-order="stroke" stroke-linejoin="round"' if halo else ""
    out = '<text x="%.1f" y="%.1f" font-size="%s" text-anchor="%s" fill="%s" font-weight="%s" dominant-baseline="middle"%s>' % (
        x, y0, size, anchor, fill, weight, extra)
    for k, l in enumerate(lines):
        out += '<tspan x="%.1f" dy="%s">%s</tspan>' % (x, "0" if k == 0 else "%.1f" % (size * lh), esc(l))
    return out + "</text>"


MATH_ENV = {k: getattr(math, k) for k in (
    "sin", "cos", "tan", "asin", "acos", "atan", "sinh", "cosh", "tanh", "exp", "log", "log10", "sqrt", "pi", "e", "floor", "ceil")}
MATH_ENV.update({"abs": abs, "ln": math.log, "cot": lambda v: math.cos(v) / math.sin(v), "min": min, "max": max})


def fig_plot(f, lang, acc, tint):
    W, H = 680, float(f.get("height", 250))
    ml, mr, mt, mb = 46, 18, (30 if f.get("ylabel") else 16), (46 if f.get("xlabel") else 34)
    x0, x1 = map(float, f["x"])
    if f.get("equal") and f.get("y"):
        yr, xr = float(f["y"][1]) - float(f["y"][0]), x1 - x0
        H = (W - ml - mr) * yr / xr + mt + mb
        if H > 368:  # taller than the 92 mm cap: make it narrower instead, so the labels keep their size
            H = 368.0
            W = int(round((H - mt - mb) * xr / yr + ml + mr))
    funcs = f.get("functions", [])
    series = []
    for k, fn in enumerate(funcs):
        code = compile(fn["f"], "<plot>", "eval")
        pts = []
        N = int(fn.get("samples", 700))
        for i in range(N + 1):
            x = x0 + (x1 - x0) * i / N
            try:
                y = float(eval(code, {"__builtins__": {}}, dict(MATH_ENV, x=x)))
                if math.isnan(y) or math.isinf(y):
                    y = None
            except (ValueError, ZeroDivisionError, OverflowError, TypeError):
                y = None
            pts.append((x, y))
        series.append((fn, pts))
    for cv in f.get("curves", []):
        cx_, cy_ = compile(cv["x"], "<x>", "eval"), compile(cv["y"], "<y>", "eval")
        t0, t1 = map(float, cv["t"])
        N = int(cv.get("samples", 900))
        pts = []
        for i in range(N + 1):
            t = t0 + (t1 - t0) * i / N
            try:
                env = dict(MATH_ENV, t=t)
                pts.append((float(eval(cx_, {"__builtins__": {}}, env)), float(eval(cy_, {"__builtins__": {}}, env))))
            except (ValueError, ZeroDivisionError, OverflowError, TypeError):
                pts.append((None, None))
        series.append((dict(cv, parametric=True), pts))
    if f.get("y"):
        y0, y1 = map(float, f["y"])
    else:
        ys = sorted(y for _, pts in series for _, y in pts if y is not None)
        if not ys:
            ys = [0, 1]
        lo, hi = ys[int(len(ys) * 0.02)], ys[int(len(ys) * 0.98) - 1 if len(ys) > 1 else 0]
        for p in f.get("points", []):
            lo, hi = min(lo, p["y"]), max(hi, p["y"])
        pad = (hi - lo) * 0.12 or 1
        y0, y1 = lo - pad, hi + pad
    px = lambda x: ml + (x - x0) / (x1 - x0) * (W - ml - mr)
    py = lambda y: mt + (y1 - y) / (y1 - y0) * (H - mt - mb)
    out = ['<svg viewBox="0 0 %d %d" class="figsvg" style="max-height:%.0fmm">' % (W, H, min(H / 4, 92))]
    PLOT_N[0] += 1
    cid = "pc%d" % PLOT_N[0]  # unique per plot: several plots share one HTML page
    out.append('<defs><clipPath id="%s"><rect x="%d" y="%d" width="%d" height="%d"/></clipPath></defs>' % (cid, ml, mt, W - ml - mr, H - mt - mb))
    for b in f.get("bands", []):
        a, c = px(max(float(b["from"]), x0)), px(min(float(b["to"]), x1))
        out.append('<rect x="%.1f" y="%d" width="%.1f" height="%d" fill="%s" opacity="0.55"/>' % (a, mt, c - a, H - mt - mb, b.get("color", tint)))
        if b.get("label"):
            out.append(svg_text((a + c) / 2, mt + 9, tx(b["label"], lang), 10.5, fill="#5b6475", maxch=int((c - a) / 6) or 4, halo=True))
    if f.get("pi_ticks"):
        xt, k = [], math.ceil(x0 / (math.pi / 2))
        while k * math.pi / 2 <= x1 + 1e-9:
            xt.append(k * math.pi / 2)
            k += 1
        def xl(v):
            k = int(round(v / (math.pi / 2)))
            if k == 0:
                return "0"
            num, den = (k, 2) if k % 2 else (k // 2, 1)
            sgn = "−" if num < 0 else ""
            num = abs(num)
            return sgn + ("" if num == 1 else str(num)) + "π" + ("/2" if den == 2 else "")
    else:
        xt = nice_ticks(x0, x1, int(f.get("xticks", 8)))
        xl = _f
    yt = nice_ticks(y0, y1, 6)
    for v in xt:
        out.append('<line x1="%.1f" y1="%d" x2="%.1f" y2="%.1f" stroke="#e4e8ef" stroke-width="1"/>' % (px(v), mt, px(v), H - mb))
        out.append(svg_text(px(v), H - mb + 13, xl(v), 10.5, fill="#5b6475"))
    for v in yt:
        out.append('<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" stroke="#e4e8ef" stroke-width="1"/>' % (ml, py(v), W - mr, py(v)))
        out.append(svg_text(ml - 6, py(v), _f(v), 10.5, anchor="end", fill="#5b6475"))
    ax = py(0) if y0 <= 0 <= y1 else H - mb
    ay = px(0) if x0 <= 0 <= x1 else ml
    out.append('<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" stroke="#3a4252" stroke-width="1.3"/>' % (ml, ax, W - mr + 6, ax))
    out.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%d" stroke="#3a4252" stroke-width="1.3"/>' % (ay, H - mb, ay, mt - 6))
    out.append('<path d="M%.1f %.1fl-7 -3.5v7z" fill="#3a4252"/>' % (W - mr + 8, ax))
    out.append('<path d="M%.1f %dl-3.5 7h7z" fill="#3a4252"/>' % (ay, mt - 8))
    if f.get("xlabel"):
        out.append(svg_text(W - mr, H - 9, tx(f["xlabel"], lang) + " →", 11, anchor="end", fill="#3a4252", weight="600"))
    if f.get("ylabel"):
        out.append(svg_text(ml - 30, 11, "↑ " + tx(f["ylabel"], lang), 11, anchor="start", fill="#3a4252", weight="600"))
    for v in f.get("vlines", []):
        out.append('<line x1="%.1f" y1="%d" x2="%.1f" y2="%d" stroke="#9aa3b2" stroke-width="1.2" stroke-dasharray="5 4"/>' % (px(v["at"]), mt, px(v["at"]), H - mb))
        if v.get("label"):
            out.append(svg_text(px(v["at"]) + 4, mt + 8, tx(v["label"], lang), 10.5, anchor="start", fill="#5b6475", halo=True))
    for v in f.get("hlines", []):
        out.append('<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" stroke="#9aa3b2" stroke-width="1.2" stroke-dasharray="5 4"/>' % (ml, py(v["at"]), W - mr, py(v["at"])))
        if v.get("label"):
            out.append(svg_text(W - mr - 4, py(v["at"]) - 8, tx(v["label"], lang), 10.5, anchor="end", fill="#5b6475", halo=True))
    span = y1 - y0
    for ar in f.get("areas", []):
        fn, pts = series[int(ar.get("f", 0))]
        a, c = float(ar["from"]), float(ar["to"])
        inside = [(x, y) for x, y in pts if a <= x <= c and y is not None]
        if len(inside) > 1:
            poly = ["%.1f,%.1f" % (px(a), ax)] + ["%.1f,%.1f" % (px(x), py(max(min(y, y1), y0))) for x, y in inside] + ["%.1f,%.1f" % (px(c), ax)]
            out.append('<polygon clip-path="url(#' + cid + ')" points="%s" fill="%s" opacity="0.55"/>' % (" ".join(poly), ar.get("color", tint)))
            if ar.get("label"):
                mx = (a + c) / 2
                out.append(svg_text(px(mx), (ax + py(max(min(dict(inside).get(min(dict(inside), key=lambda v: abs(v - mx)), 0), y1), y0))) / 2,
                                    tx(ar["label"], lang), 11, weight="700", fill=acc))
    for k, (fn, pts) in enumerate(series):
        col = fn.get("color") or ([acc] + SECOND)[k % (len(SECOND) + 1)]
        segs, cur, prev = [], [], None
        if fn.get("parametric"):
            for x, y in pts:
                ok = x is not None and y is not None and abs(y - (y0 + y1) / 2) < span * 4 and abs(x - (x0 + x1) / 2) < (x1 - x0) * 4
                if not ok or (cur and (abs(y - cur[-1][1]) > span * 0.6 or abs(x - cur[-1][0]) > (x1 - x0) * 0.6)):
                    if len(cur) > 1:
                        segs.append(cur)
                    cur = [(x, y)] if ok else []
                    continue
                cur.append((x, y))
            pts = []
        for x, y in pts:
            if y is None or y < y0 - span * 3 or y > y1 + span * 3 or (prev is not None and abs(y - prev) > span * 0.9):
                if len(cur) > 1:
                    segs.append(cur)
                cur = [] if y is None or y < y0 - span * 3 or y > y1 + span * 3 else [(x, y)]
                prev = y
                continue
            cur.append((x, y))
            prev = y
        if len(cur) > 1:
            segs.append(cur)
        dash = ' stroke-dasharray="7 5"' if fn.get("dashed") else ""
        for sg in segs:
            out.append('<polyline clip-path="url(#' + cid + ')" fill="none" stroke="%s" stroke-width="2.4"%s stroke-linejoin="round" points="%s"/>' % (
                col, dash, " ".join("%.1f,%.1f" % (px(x), py(y)) for x, y in sg)))
    labelled = [(fn, k) for k, (fn, _) in enumerate(series) if fn.get("label")]
    pos = f.get("legend", "tr")
    if len(labelled) < 2 and f.get("legend") in (None, "tr"):
        labelled = []
    if pos == "none":
        labelled = []
    if labelled:
        lw = max(len(tx(fn["label"], lang)) for fn, _ in labelled) * 6.1 + 40
        lh_ = 15 * len(labelled) + 6
        lx = (ml + 8) if pos in ("tl", "bl") else (W - mr - lw - 6)
        ly = (mt + 1) if pos in ("tl", "tr") else (H - mb - lh_ - 4)
        out.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%d" rx="5" fill="#fff" fill-opacity="0.9" stroke="#e4e8ef"/>' % (lx, ly, lw + 2, lh_))
    for i, (fn, k) in enumerate(labelled):
        col = fn.get("color") or ([acc] + SECOND)[k % (len(SECOND) + 1)]
        yy = ly + 9 + i * 15
        x_l = lx + 6
        out.append('<line x1="%.1f" y1="%d" x2="%.1f" y2="%d" stroke="%s" stroke-width="2.6"/>' % (x_l, yy, x_l + 20, yy, col))
        out.append(svg_text(x_l + 26, yy, tx(fn["label"], lang), 11, anchor="start"))
    for p in f.get("points", []):
        out.append('<circle cx="%.1f" cy="%.1f" r="4" fill="#fff" stroke="%s" stroke-width="2"/>' % (px(p["x"]), py(p["y"]), p.get("color", "#c2410c")))
        if p.get("label"):
            dx = p.get("dx", 7)
            out.append(svg_text(px(p["x"]) + dx, py(p["y"]) - p.get("dy", 11), tx(p["label"], lang), 10.5,
                                anchor="start" if dx >= 0 else "end", fill="#3a4252", weight="600", halo=True))
    out.append("</svg>")
    return "".join(out)


def fig_bars(f, lang, acc, tint):
    items = f["items"]
    W = 680
    hl = set(f.get("highlight", []))
    unit = tx(f.get("unit"), lang)
    vals = [float(i["value"]) for i in items]
    vmin, vmax = min(0, min(vals)), max(0, max(vals))
    if f.get("horizontal"):
        bh, gap = 18, 7
        H = 20 + len(items) * (bh + gap)
        lw = 150
        px = lambda v: lw + (v - vmin) / ((vmax - vmin) or 1) * (W - lw - 70)
        out = ['<svg viewBox="0 0 %d %d" class="figsvg">' % (W, H)]
        for k, it in enumerate(items):
            y = 10 + k * (bh + gap)
            v = float(it["value"])
            col = acc if (tx(it["label"], lang) in hl or not hl) else "#b9c2d0"
            out.append('<rect x="%.1f" y="%d" width="%.1f" height="%d" rx="3" fill="%s"/>' % (min(px(0), px(v)), y, abs(px(v) - px(0)), bh, it.get("color", col)))
            out.append(svg_text(lw - 8, y + bh / 2, tx(it["label"], lang), 11, anchor="end"))
            out.append(svg_text(max(px(v), px(0)) + 6, y + bh / 2, _f(v) + (" " + unit if unit else ""), 10.5, anchor="start", fill="#5b6475"))
        out.append('<line x1="%.1f" y1="4" x2="%.1f" y2="%d" stroke="#3a4252" stroke-width="1.2"/></svg>' % (px(0), px(0), H - 4))
        return "".join(out)
    H = float(f.get("height", 220))
    mt, mb, ml = (34 if vmax <= 0 else 22), (16 if vmax <= 0 else 40), 40
    n = len(items)
    bw = min(56, (W - ml - 20) / n * 0.62)
    step = (W - ml - 20) / n
    py = lambda v: mt + (vmax - v) / ((vmax - vmin) or 1) * (H - mt - mb)
    out = ['<svg viewBox="0 0 %d %d" class="figsvg">' % (W, H)]
    for v in nice_ticks(vmin, vmax, 5):
        out.append('<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" stroke="#e4e8ef"/>' % (ml, py(v), W - 10, py(v)))
        out.append(svg_text(ml - 6, py(v), _f(v), 10, anchor="end", fill="#5b6475"))
    for k, it in enumerate(items):
        v = float(it["value"])
        x = ml + step * k + (step - bw) / 2
        col = it.get("color") or (acc if (tx(it["label"], lang) in hl or not hl) else "#b9c2d0")
        out.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="3" fill="%s"/>' % (x, min(py(v), py(0)), bw, abs(py(v) - py(0)), col))
        out.append(svg_text(x + bw / 2, (py(v) - 9) if v >= 0 else (py(v) + 10), _f(v), 10.5, fill="#3a4252", weight="600"))
        ly = (py(0) - 12) if vmax <= 0 else (H - mb + 14)
        out.append(svg_text(x + bw / 2, ly, tx(it["label"], lang), 10.5, maxch=max(6, int(step / 6.2))))
    out.append('<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" stroke="#3a4252" stroke-width="1.2"/>' % (ml, py(0), W - 10, py(0)))
    if unit:
        out.append(svg_text(ml - 4, 8, unit, 10.5, anchor="start", fill="#5b6475"))
    return "".join(out) + "</svg>"


def fig_ranges(f, lang, acc, tint):
    items = f["items"]
    W, H = 680, float(f.get("height", 230))
    lo = min(0, min(float(i["lo"]) for i in items))
    hi = max(0, max(float(i["hi"]) for i in items))
    pad = (hi - lo) * 0.18 or 5
    y0, y1 = lo - pad, hi + pad
    mt, mb = 14, 14
    py = lambda v: mt + (y1 - v) / (y1 - y0) * (H - mt - mb)
    out = ['<svg viewBox="0 0 %d %d" class="figsvg"><defs>'
           '<pattern id="hh" width="7" height="7" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><line x1="0" y1="0" x2="0" y2="7" stroke="%s" stroke-width="2" opacity="0.45"/></pattern>'
           '<pattern id="hs" width="7" height="7" patternUnits="userSpaceOnUse" patternTransform="rotate(-45)"><line x1="0" y1="0" x2="0" y2="7" stroke="#c2410c" stroke-width="2" opacity="0.4"/></pattern>'
           '</defs>' % (W, H, HOLE_C)]
    out.append('<line x1="60" y1="%.1f" x2="%d" y2="%.1f" stroke="#1d2433" stroke-width="1.6"/>' % (py(0), W - 20, py(0)))
    out.append(svg_text(56, py(0), "0", 11, anchor="end", weight="700"))
    if f.get("zero"):
        out.append(svg_text(W - 22, py(0) - 9, tx(f["zero"], lang) + " (zero line)" if lang == "en" else tx(f["zero"], lang) + " (Nulllinie)", 11, anchor="end", fill="#3a4252"))
    n = len(items)
    step = (W - 140) / n
    for k, it in enumerate(items):
        a, b = float(it["lo"]), float(it["hi"])
        x = 90 + step * k + step * 0.18
        w = step * 0.5
        hole = it.get("kind", "hole") == "hole"
        fill = "url(#hh)" if hole else "url(#hs)"
        stroke = HOLE_C if hole else SHAFT_C
        out.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="%s" stroke="%s" stroke-width="2"/>' % (x, py(b), w, max(2, py(a) - py(b)), fill, stroke))
        out.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="%s" opacity="0.18"/>' % (x, py(b), w, max(2, py(a) - py(b)), stroke))
        out.append(svg_text(x + w / 2, (py(a) + py(b)) / 2, tx(it["label"], lang), 13, weight="700", fill=stroke))
        u = f.get("unit", "")
        out.append(svg_text(x + w + 5, py(b), ("+" if b > 0 else "") + _f(b) + " " + u, 10.5, anchor="start", fill="#3a4252"))
        out.append(svg_text(x + w + 5, py(a), ("+" if a > 0 else "") + _f(a) + " " + u, 10.5, anchor="start", fill="#3a4252"))
    return "".join(out) + "</svg>"


def fig_matrix(f, lang, acc, tint):
    rows = f["cells"]
    nr, nc = len(rows), max(len(r) for r in rows)
    W = 680
    cw = (W - 120) / nc
    ch = float(f.get("cell_height", 58))
    H = 20 + nr * ch + (22 if f.get("xticks") else 0) + (22 if f.get("xlabel") else 0)
    out = ['<svg viewBox="0 0 %d %.0f" class="figsvg">' % (W, H)]
    x0, y0 = 100, 14
    shades = [tint, "#ffffff"]
    for r, row in enumerate(rows):
        for c in range(nc):
            text = tx(row[c], lang) if c < len(row) else ""
            out.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="6" fill="%s" stroke="%s" stroke-width="1.5"/>' % (
                x0 + c * cw + 3, y0 + r * ch + 3, cw - 6, ch - 6, shades[(r + c) % 2], acc))
            out.append(svg_text(x0 + c * cw + cw / 2, y0 + r * ch + ch / 2, text, 12, maxch=max(8, int(cw / 7.2)), weight="600"))
    for r, t in enumerate(f.get("yticks", [])):
        out.append(svg_text(x0 - 8, y0 + r * ch + ch / 2, tx(t, lang), 10.5, anchor="end", fill="#5b6475", maxch=14))
    for c, t in enumerate(f.get("xticks", [])):
        out.append(svg_text(x0 + c * cw + cw / 2, y0 + nr * ch + 12, tx(t, lang), 10.5, fill="#5b6475"))
    if f.get("xlabel"):
        out.append(svg_text(x0 + nc * cw / 2, H - 8, "→ " + tx(f["xlabel"], lang), 11.5, weight="600", fill=acc))
    if f.get("ylabel"):
        out.append('<text x="14" y="%.1f" font-size="11.5" font-weight="600" fill="%s" text-anchor="middle" transform="rotate(-90 14 %.1f)">%s →</text>' % (
            y0 + nr * ch / 2, acc, y0 + nr * ch / 2, esc(tx(f["ylabel"], lang))))
    return "".join(out) + "</svg>"


def fig_pyramid(f, lang, acc, tint):
    levels = f["levels"]
    n = len(levels)
    W, lh = 680, 34
    H = n * lh + 16
    out = ['<svg viewBox="0 0 %d %d" class="figsvg">' % (W, H)]
    cx, top, wmax = 165, 8, 300
    for k, lv in enumerate(levels):
        wt = 24 + k * (wmax - 24) / n
        wb = 24 + (k + 1) * (wmax - 24) / n
        y = top + k * lh
        op = 0.3 + 0.7 * (k + 1) / n
        out.append('<path d="M%.1f %.1f L%.1f %.1f L%.1f %.1f L%.1f %.1f Z" fill="%s" fill-opacity="%.2f" stroke="#fff" stroke-width="2"/>' % (
            cx - wt / 2, y, cx + wt / 2, y, cx + wb / 2, y + lh, cx - wb / 2, y + lh, acc, op))
        out.append('<path d="M%.1f %.1f H340" stroke="#c9d0db" stroke-width="1" stroke-dasharray="3 3"/>' % (cx + (wt + wb) / 4 + 4, y + lh / 2))
        out.append(svg_text(348, y + lh / 2, tx(lv, lang), 11.5, anchor="start", maxch=52, weight="600"))
    return "".join(out) + "</svg>"


def fig_cycle(f, lang, acc, tint):
    steps = f["steps"]
    n = len(steps)
    W, H = 680, float(f.get("height", 250))
    cx, cy = W / 2, H / 2
    rx, ry = min(W / 2 - 90, 235), H / 2 - 32
    out = ['<svg viewBox="0 0 %d %.0f" class="figsvg"><defs><marker id="cyc" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 0L10 5L0 10z" fill="%s"/></marker></defs>' % (W, H, acc)]
    pt = lambda a: (cx + rx * math.cos(a), cy + ry * math.sin(a))
    gap = 0.3 if n > 4 else 0.22
    for k in range(n):
        a1 = -math.pi / 2 + 2 * math.pi * (k + gap) / n
        a2 = -math.pi / 2 + 2 * math.pi * (k + 1 - gap) / n
        (x1, y1), (x2, y2) = pt(a1), pt(a2)
        out.append('<path d="M%.1f %.1f A%.1f %.1f 0 0 1 %.1f %.1f" fill="none" stroke="%s" stroke-width="2.2" marker-end="url(#cyc)"/>' % (x1, y1, rx, ry, x2, y2, acc))
    bw = 136 if n > 4 else 130
    for k, st in enumerate(steps):
        x, y = pt(-math.pi / 2 + 2 * math.pi * k / n)
        out.append('<rect x="%.1f" y="%.1f" width="%d" height="40" rx="10" fill="%s" stroke="%s" stroke-width="1.6"/>' % (x - bw / 2, y - 20, bw, tint, acc))
        out.append(svg_text(x, y, tx(st, lang), 11.5, maxch=19, weight="600"))
    if f.get("center"):
        out.append(svg_text(cx, cy, tx(f["center"], lang), 12.5, maxch=18, weight="700", fill=acc))
    return "".join(out) + "</svg>"


def fig_flow(f, lang, acc, tint):
    nodes = f["nodes"]
    notes = f.get("notes", [])
    n = len(nodes)
    W = 680
    if f.get("vertical"):
        bh, gap = 34, 22
        H = n * bh + (n - 1) * gap + 10
        out = ['<svg viewBox="0 0 %d %d" class="figsvg">' % (W, H)]
        for k, t in enumerate(nodes):
            y = 5 + k * (bh + gap)
            out.append('<rect x="190" y="%d" width="300" height="%d" rx="8" fill="%s" stroke="%s" stroke-width="1.6"/>' % (y, bh, tint if k % 2 == 0 else "#fff", acc))
            out.append(svg_text(340, y + bh / 2, tx(t, lang), 11.5, maxch=44, weight="600"))
            if k < n - 1:
                out.append('<path d="M340 %d v%d" stroke="%s" stroke-width="2"/><path d="M334 %d l6 9 6 -9z" fill="%s"/>' % (y + bh, gap - 8, acc, y + bh + gap - 9, acc))
            if k < len(notes) and notes[k]:
                out.append(svg_text(500, y + bh / 2, tx(notes[k], lang), 10.5, anchor="start", fill="#5b6475", maxch=26))
        return "".join(out) + "</svg>"
    bw = (W - (n - 1) * 26) / n
    H = 74 if any(notes) else 52
    out = ['<svg viewBox="0 0 %d %d" class="figsvg">' % (W, H)]
    for k, t in enumerate(nodes):
        x = k * (bw + 26)
        out.append('<rect x="%.1f" y="4" width="%.1f" height="42" rx="8" fill="%s" stroke="%s" stroke-width="1.6"/>' % (x + 1, bw - 2, tint if k % 2 == 0 else "#fff", acc))
        out.append(svg_text(x + bw / 2, 25, tx(t, lang), 11, maxch=max(8, int(bw / 6.4)), weight="600"))
        if k < n - 1:
            out.append('<path d="M%.1f 25 h14" stroke="%s" stroke-width="2"/><path d="M%.1f 19 l9 6 -9 6z" fill="%s"/>' % (x + bw + 1, acc, x + bw + 14, acc))
        if k < len(notes) and notes[k]:
            out.append(svg_text(x + bw / 2, 60, tx(notes[k], lang), 10, fill="#5b6475", maxch=max(8, int(bw / 5.8))))
    return "".join(out) + "</svg>"


def fig_orbitals(f, lang, acc, tint):
    rows = f["rows"]
    W = 680
    rh = 46
    H = len(rows) * rh + 6
    size = {"s": 1, "p": 3, "d": 5, "f": 7}
    out = ['<svg viewBox="0 0 %d %d" class="figsvg">' % (W, H)]
    for r, row in enumerate(rows):
        y = 6 + r * rh
        out.append(svg_text(8, y + 17, tx(row.get("label", ""), lang), 13, anchor="start", weight="700", fill=acc))
        x = 80
        for sub, ne in row["config"]:
            nb = size.get(sub[-1], 1)
            boxes = [0] * nb
            for e in range(int(ne)):
                boxes[e % nb] += 1
            for b in range(nb):
                bx = x + b * 24
                out.append('<rect x="%d" y="%d" width="24" height="26" fill="#fff" stroke="#3a4252" stroke-width="1.4"/>' % (bx, y + 4))
                if boxes[b] >= 1:
                    out.append('<path d="M%d %d v-16 m-4 5 l4 -5 4 5" stroke="%s" stroke-width="1.8" fill="none"/>' % (bx + 8, y + 25, acc))
                if boxes[b] == 2:
                    out.append('<path d="M%d %d v16 m-4 -5 l4 5 4 -5" stroke="#c2410c" stroke-width="1.8" fill="none"/>' % (bx + 16, y + 9))
            out.append(svg_text(x + nb * 12, y + 40, sub + ("" if not ne else "") , 10.5, fill="#5b6475"))
            x += nb * 24 + 18
    return "".join(out) + "</svg>"


def fig_gantt(f, lang, acc, tint):
    tasks = f["tasks"]
    W = 680
    end = max(float(t["start"]) + float(t["dur"]) for t in tasks)
    rh = 24
    H = len(tasks) * rh + 34
    lw = 150
    px = lambda v: lw + v / end * (W - lw - 20)
    out = ['<svg viewBox="0 0 %d %d" class="figsvg">' % (W, H)]
    for v in nice_ticks(0, end, 10):
        out.append('<line x1="%.1f" y1="4" x2="%.1f" y2="%d" stroke="#e4e8ef"/>' % (px(v), px(v), H - 24))
        out.append(svg_text(px(v), H - 14, _f(v), 10, fill="#5b6475"))
    if f.get("unit"):
        out.append(svg_text(W - 20, H - 2, tx(f["unit"], lang), 10, anchor="end", fill="#5b6475"))
    for k, t in enumerate(tasks):
        y = 6 + k * rh
        col = "#c2410c" if t.get("critical") else acc
        out.append(svg_text(lw - 8, y + 9, tx(t["label"], lang), 11, anchor="end", maxch=24))
        out.append('<rect x="%.1f" y="%d" width="%.1f" height="16" rx="4" fill="%s" opacity="0.85"/>' % (px(float(t["start"])), y + 1, px(float(t["start"]) + float(t["dur"])) - px(float(t["start"])), col))
    return "".join(out) + "</svg>"


def fig_star(f, lang, acc, tint):
    W, H = 680, 236
    cx, cy = W / 2, H / 2
    items = f["items"][:4]
    pos = [(cx, 26), (W - 110, cy), (cx, H - 26), (110, cy)]
    out = ['<svg viewBox="0 0 %d %d" class="figsvg"><defs><marker id="st" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto">'
           '<path d="M0 0L10 5L0 10z" fill="%s"/></marker></defs>' % (W, H, acc)]
    out.append('<rect x="%.1f" y="%.1f" width="220" height="54" rx="12" fill="%s" stroke="%s" stroke-width="2"/>' % (cx - 110, cy - 27, acc, acc))
    out.append(svg_text(cx, cy, tx(f["center"], lang), 12.5, maxch=28, weight="700", fill="#fff"))
    ends = [(cx, cy - 29), (cx + 112, cy), (cx, cy + 29), (cx - 112, cy)]
    for k, it in enumerate(items):
        x, y = pos[k]
        out.append('<rect x="%.1f" y="%.1f" width="200" height="40" rx="10" fill="%s" stroke="%s" stroke-width="1.6"/>' % (x - 100, y - 20, tint, acc))
        out.append(svg_text(x, y, tx(it, lang), 11.5, maxch=28, weight="600"))
        sx, sy = [(x, y + 21), (x - 101, y), (x, y - 21), (x + 101, y)][k]
        ex, ey = ends[k]
        out.append('<path d="M%.1f %.1f L%.1f %.1f" stroke="%s" stroke-width="2.2" marker-end="url(#st)"/>' % (sx, sy, ex, ey, acc))
    return "".join(out) + "</svg>"


def fig_compare(f, lang, acc, tint):
    cols = f["columns"]
    h = '<div class="cmp">'
    for c in cols:
        h += '<div class="cmpc"><div class="cmpt">%s</div><ul>%s</ul></div>' % (
            inline(tx(c.get("title", ""), lang)), "".join("<li>%s</li>" % inline(tx(i, lang)) for i in c.get("items", [])))
    return h + "</div>"


HOLE_C, HOLE_BG, SHAFT_C, SHAFT_BG = "#1d4ed8", "#dbeafe", "#c2410c", "#ffedd5"
FIT_DEFS = ('<defs><pattern id="fitH" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">'
            '<line x1="0" y1="0" x2="0" y2="6" stroke="#1d4ed8" stroke-width="1.2" opacity="0.6"/></pattern>'
            '<pattern id="fitS" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(-45)">'
            '<line x1="0" y1="0" x2="0" y2="6" stroke="#c2410c" stroke-width="1.2" opacity="0.6"/></pattern></defs>')


def _dim_arrow(x, ya, yb, col, label):
    """Vertical dimension arrow between ya and yb (SVG y), heads at both ends, a circled number beside it."""
    if abs(yb - ya) < 3:
        return ""
    top, bot = min(ya, yb), max(ya, yb)
    out = '<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="1.5"/>' % (x, top + 4, x, bot - 4, col)
    out += '<path d="M%.1f %.1fl-3.6 7h7.2z" fill="%s"/><path d="M%.1f %.1fl-3.6 -7h7.2z" fill="%s"/>' % (x, top, col, x, bot, col)
    if label:
        out += svg_text(x + 6, (top + bot) / 2, label, 12.5, anchor="start", fill=col, weight="700", halo=True)
    return out


def fig_fit(f, lang, acc, tint, mini=False):
    """Tolerance zones of hole (blue) and shaft (orange) at the zero line, one or more panels side by side."""
    panels = f.get("panels") or [f]
    mini = mini or f.get("mini")
    n = len(panels)
    W = float(f.get("w", 680)) if not mini else 220
    H = float(f.get("height", 118 if mini else (236 if n > 1 else 260)))
    pw = W / n
    unit = f.get("unit", "µm")
    out = ['<svg viewBox="0 0 %d %.0f" class="figsvg">' % (W, H), FIT_DEFS]
    for k, p in enumerate(panels):
        ox = k * pw
        if k:
            out.append('<line x1="%.1f" y1="6" x2="%.1f" y2="%.1f" stroke="#e5e7eb" stroke-width="1"/>' % (ox, ox, H - 6))
        hole = sorted(float(v) for v in p["hole"])
        shaft = sorted(float(v) for v in p["shaft"])
        title = tx(p.get("title"), lang)
        note = tx(p.get("note"), lang)
        grid = float(f.get("grid") or p.get("grid") or 0) if not mini else 0
        mt = (12 if not title else 30) if not mini else 10
        mb = (14 + 15 * len(wrap(note, int(pw / 6.4)))) if note and not mini else (34 if mini else 14)
        lo, hi = min(hole + shaft + [0.0]), max(hole + shaft + [0.0])
        pad = (hi - lo) * (0.16 if not mini else 0.1) or 5
        y0, y1 = lo - pad, hi + pad
        py = lambda v: mt + (y1 - v) / (y1 - y0) * (H - mt - mb)
        left = ox + (pw * 0.05 if not grid else 62)
        right = ox + pw * 0.95
        if grid:
            g = grid
            v = math.ceil(y0 / g) * g
            while v <= y1 + 1e-9:
                out.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="#e8ecf1" stroke-width="1"/>' % (left, py(v), right, py(v)))
                lab = _f(v / 1000.0) if unit == "µm" else _f(v)
                if v > 0:
                    lab = "+" + lab
                out.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="#374151" stroke-width="1.1"/>' % (left - 4, py(v), left + 4, py(v)))
                out.append(svg_text(left - 8, py(v), lab, 10.5, anchor="end", fill="#4b5563"))
                v += g
            xs = left + 18
            while xs < right:
                out.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="#eef1f5" stroke-width="1"/>' % (xs, py(y1), xs, py(y0)))
                xs += 18
            out.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="#374151" stroke-width="1.2"/>' % (left, py(y0), left, py(y1) - 6))
            out.append('<path d="M%.1f %.1fl-3.5 7h7z" fill="#374151"/>' % (left, py(y1) - 8))
        if title:
            out.append(svg_text(ox + pw / 2, 13, title, 11.5 if n > 1 else 12.5, fill=p.get("color", acc), weight="700", maxch=int(pw / 6.6)))
        out.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="#111827" stroke-width="%s"/>' % (
            left, py(0), right, py(0), "1.4" if mini else "1.8"))
        if p.get("zero") and not mini:
            out.append(svg_text(right, py(0) + 11, tx(p["zero"], lang), 11, anchor="end", fill="#111827", weight="700"))
        bw = pw * (0.17 if n > 1 else 0.13) if not mini else pw * 0.2
        hx = left + (pw * 0.1 if not grid else pw * 0.12) if not mini else ox + pw * 0.18
        sx = hx + bw + (pw * (0.12 if n > 1 else 0.16) if not mini else pw * 0.22)
        boxes =((hole, hx, HOLE_C, HOLE_BG, "fitH", p.get("hole_label", "")),
                 (shaft, sx, SHAFT_C, SHAFT_BG, "fitS", p.get("shaft_label", "")))
        for (a, b), x, col, bg, pat, lab in boxes:
            top, bot = py(b), py(a)
            h = max(3.0, bot - top)
            out.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="%s"/>' % (x, top, bw, h, bg))
            out.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="url(#%s)" stroke="%s" stroke-width="%s"/>' % (
                x, top, bw, h, pat, col, "1.4" if mini else "1.8"))
            if lab and not mini:
                if h >= 17:
                    out.append(svg_text(x + bw / 2, top + h / 2, lab, 12.5 if n > 1 else 13.5, fill=col, weight="800", halo=True))
                else:
                    out.append(svg_text(x + bw / 2, top - 9 if b > 0 or a >= 0 else bot + 10, lab, 12, fill=col, weight="800", halo=True))
            if p.get("values") and not mini:
                for v, yy in ((b, top), (a, bot)):
                    if v == 0 and (a < 0 < b or (a == 0 and b == 0)):
                        continue
                    txt = ("+" if v > 0 else "") + _f(v)
                    side = x - 4 if x == hx else x + bw + 4
                    out.append(svg_text(side, yy, txt, 10, anchor="end" if x == hx else "start", fill="#92400e", halo=True))
        if mini:
            out.append(svg_text(hx + bw / 2, H - 22, p.get("hole_label") or "H", 10, fill=HOLE_C, weight="700"))
            out.append(svg_text(sx + bw / 2, H - 22, p.get("shaft_label") or ("Welle" if lang == "de" else "shaft"), 10, fill=SHAFT_C, weight="700"))
            if title:
                out.append(svg_text(ox + pw / 2, H - 6, title, 11, fill="#111827", weight="700"))
        if p.get("arrows") and not mini:
            gub, glb, gus, gls = hole[1], hole[0], shaft[1], shaft[0]
            x1 = sx + bw + (pw * 0.1 if n > 1 else pw * 0.12)
            x2 = (hx + bw + sx) / 2
            green = "#15803d"
            for yv, xa in ((gub, hx + bw), (gls, sx + bw)):
                out.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="1" stroke-dasharray="4 3"/>' % (xa, py(yv), x1, py(yv), green))
            out.append(_dim_arrow(x1, py(gub), py(gls), green, "①"))
            for yv, xa in ((glb, hx + bw), (gus, sx)):
                if abs(xa - x2) > 2:
                    out.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="1" stroke-dasharray="4 3"/>' % (min(xa, x2), py(yv), max(xa, x2), py(yv), green))
            out.append(_dim_arrow(x2, py(glb), py(gus), green, "②"))
        if note and not mini:
            out.append(svg_text(ox + pw / 2, H - 8 - 7.5 * (len(wrap(note, int(pw / 6.4))) - 1), note, 10.5, fill="#374151", maxch=int(pw / 6.4)))
    out.append("</svg>")
    return "".join(out)


FIGS = {"plot": fig_plot, "bars": fig_bars, "ranges": fig_ranges, "matrix": fig_matrix, "pyramid": fig_pyramid,
        "cycle": fig_cycle, "flow": fig_flow, "star": fig_star, "orbitals": fig_orbitals, "gantt": fig_gantt, "compare": fig_compare,
        "fit": fig_fit, "svg": lambda f, lang, acc, tint: tx(f["svg"], lang)}


def figure_body(f, lang, acc, tint, mini=False):
    fn = FIGS.get(f.get("type"))
    if not fn:
        return ""
    CUR_LANG[0] = lang
    try:
        return fig_fit(f, lang, acc, tint, mini=mini) if f.get("type") == "fit" else fn(f, lang, acc, tint)
    except Exception as e:  # a broken figure must never stop the PDF
        sys.stderr.write("figure %r failed: %s\n" % (f.get("type"), e))
        return ""


def figure_html(f, lang, acc, tint, inline_fig=False):
    body = figure_body(f, lang, acc, tint)
    if not body:
        return ""
    title = tx(f.get("title"), lang)
    cap = tx(f.get("caption"), lang)
    return '<figure class="fig%s" data-place="%s">%s%s%s</figure>' % (
        " inl" if inline_fig else "", "A" if f.get("place") == "A" else "B",
        ('<div class="figt">%s<span>%s</span></div>' % (icon("figures", "3.6mm"), inline(title))) if title else "",
        body, ('<figcaption>%s</figcaption>' % inline(cap)) if cap else "")


# ---------------------------------------------------------------- page

CSS = r"""
@page { size: A4; margin: 0; }
:root { --acc: #1f4e8c; --deep: #183b69; --tint: #e9f0fb; --ink: #111827; --ink2: #374151; --muted: #6b7280;
        --line: #d5dae2; --zebra: #f3f5f8; }
* { box-sizing: border-box; -webkit-print-color-adjust: exact; print-color-adjust: exact; }
html, body { margin: 0; padding: 0; background: #fff; }
body { font-family: "Inter", -apple-system, "SF Pro Text", "Helvetica Neue", Helvetica, Arial, sans-serif; color: var(--ink);
       font-size: 9.8pt; line-height: 1.38; -webkit-font-smoothing: antialiased; }
#src { display: none; }
.page { width: 210mm; height: 297mm; position: relative; display: flex; flex-direction: column; overflow: hidden;
        break-after: page; page-break-after: always; }
.page:last-child { break-after: auto; page-break-after: auto; }
.body { flex: 1 1 auto; overflow: hidden; padding: 0 16mm; position: relative; }
.k-B .body { padding-top: 13mm; }
.foot { flex: 0 0 12mm; margin: 0 16mm; display: flex; align-items: center; justify-content: space-between;
        font-size: 7.3pt; color: #9ca3af; gap: 6mm; }
.foot span:first-child { overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.foot .pn { white-space: nowrap; }
/* headers */
.hbig { flex: 0 0 auto; margin: 0 16mm 2.8mm; padding: 12mm 0 3mm; border-bottom: 1.4pt solid var(--acc); }
.hbig .kicker { display: flex; align-items: center; gap: 1.6mm; font-size: 7.3pt; font-weight: 700; letter-spacing: .08em;
                text-transform: uppercase; color: var(--acc); margin-bottom: 1.8mm; }
.hbig .kicker .ic { flex: 0 0 auto; }
.hbig .tl { font-size: 14.6pt; font-weight: 750; line-height: 1.22; color: var(--deep); letter-spacing: -.01em; }
.hbig .tl i { font-style: normal; color: #c3c9d2; padding: 0 1.5mm; font-weight: 400; }
.hbig .tl .lab { background: var(--deep); color: #fff; border-radius: 1.2mm; padding: .1mm 1.8mm; }
.hsmall { flex: 0 0 auto; margin: 0 16mm 2.6mm; padding: 10mm 0 1.6mm; display: flex; justify-content: space-between;
          align-items: flex-end; border-bottom: .6pt solid var(--line); font-size: 7.6pt; color: var(--muted); gap: 4mm; }
.hsmall b { color: var(--deep); }
.hsmall .ttl { overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.hsmall .sec { color: var(--acc); font-weight: 700; text-transform: uppercase; letter-spacing: .07em; font-size: 6.9pt; white-space: nowrap; }
/* paper version */
h2.sec { display: flex; align-items: center; gap: 1.6mm; color: var(--deep); font-size: 10.8pt; font-weight: 750; margin: 2.8mm 0 1.2mm;
         break-after: avoid; }
h2.sec .ic { color: var(--acc); flex: 0 0 auto; }
.callout { background: var(--tint); border-left: 1.2mm solid var(--acc); border-radius: 1.4mm; padding: 1.8mm 3mm; }
.callout p { margin: .4mm 0; }
.terms { border: .6pt solid var(--line); border-radius: 1.4mm; overflow: hidden; }
.trm { display: grid; grid-template-columns: minmax(28mm, 32%) 1fr; gap: 2.4mm; padding: .85mm 2.4mm; border-bottom: .5pt solid var(--line); }
.trm:last-child { border-bottom: 0; }
.trm:nth-child(even) { background: var(--zebra); }
.trm b { color: var(--deep); }
.trm.one { grid-template-columns: 1fr; }
.trm.sub { padding-left: 8mm; }
ul.l, ol.l { margin: .8mm 0; padding-left: 4.8mm; }
ul.l > li, ol.l > li { margin: .45mm 0; }
ul.l > li::marker { color: var(--acc); }
ol.l > li::marker { color: var(--deep); font-weight: 700; }
ul.l2, ol.l2 { margin: .3mm 0; padding-left: 4.4mm; }
ul.unclear > li::marker { content: "? "; color: #c2410c; font-weight: 700; }
ul.mistakes > li::marker { content: "✗ "; color: #b91c1c; }
.minor { font-size: .9em; color: var(--ink2); }
p { margin: 1mm 0; }
code { font-family: "SF Mono", Menlo, monospace; font-size: .86em; background: #f1f3f6; border-radius: .8mm; padding: 0 .8mm; }
.xtra { font-size: .72em; font-weight: 700; color: #92400e; background: #fef3c7; border: .5pt solid #f0c36d; border-radius: 2mm;
        padding: 0 1.2mm; vertical-align: .1em; }
sub, sup { font-size: .72em; line-height: 0; }
.tol { display: inline-flex; flex-direction: column; vertical-align: middle; font-size: .7em; line-height: 1.04; margin-left: .5mm; text-align: left; }
.c-blue { color: #1d4ed8; font-weight: 650; } .c-orange { color: #c2410c; font-weight: 650; } .c-green { color: #15803d; font-weight: 650; }
.c-red { color: #b91c1c; font-weight: 650; } .c-brown { color: #92400e; font-weight: 650; } .c-gray { color: var(--muted); }
.c-mark { background: #fef08a; border-radius: .6mm; padding: 0 .5mm; }
table.t th .c-blue { color: #bfd4ff; } table.t th .c-orange { color: #fdc39a; } table.t th .c-green { color: #b6f0c8; }
table.t th .c-red { color: #fecaca; } table.t th .c-brown { color: #fde68a; } table.t th .c-gray { color: #d1d5db; }
/* drawn diagrams */
.flow, .formulas { margin: 1.3mm 0; padding: 1.8mm 2.6mm; background: #f8fafc; border: .6pt solid var(--line); border-radius: 1.6mm; }
.frow { display: flex; flex-wrap: wrap; align-items: center; gap: 1.1mm; margin: .5mm 0; }
.node { display: inline-block; border: .8pt solid var(--acc); background: #fff; border-radius: 1.4mm; padding: .45mm 1.8mm; font-size: .94em; }
.node.n0 { background: var(--tint); }
.bdg { font-weight: 700; color: var(--deep); border: .8pt solid var(--acc); border-radius: 1.2mm; padding: 0 1.3mm; font-size: .86em; background: #fff; }
.fsep { display: inline-block; width: 2.4mm; }
.arw { color: var(--acc); display: inline-flex; }
.ar { width: 5.4mm; height: 3mm; }
.ar.left { transform: scaleX(-1); }
.fdown { display: flex; align-items: center; gap: 1.6mm; color: var(--acc); height: 5mm; }
.ad { width: 2.6mm; height: 4.6mm; }
.ad.up { transform: rotate(180deg); }
.fnote { font-size: .84em; color: var(--muted); font-style: italic; }
.ftext { color: var(--ink2); font-style: italic; font-size: .95em; }
.tag { font-size: .76em; background: var(--acc); color: #fff; border-radius: 2.4mm; padding: .15mm 1.6mm; margin-left: .6mm; font-weight: 600; }
.formula { display: inline-block; font-weight: 600; color: var(--deep); background: #fff; border: .6pt solid var(--line);
           border-left: 1mm solid var(--acc); border-radius: 1.2mm; padding: .45mm 2.2mm; }
.fgap { height: 1.2mm; }
/* tables */
table.t { border-collapse: collapse; width: 100%; margin: 1.4mm 0 1.8mm; font-size: .94em; }
table.t th { background: var(--deep); color: #fff; text-align: left; padding: 1mm 2mm; font-weight: 700; border: .5pt solid var(--deep);
             vertical-align: bottom; line-height: 1.25; }
table.t td { padding: .85mm 2mm; border: .5pt solid var(--line); vertical-align: top; }
table.t tbody tr:nth-child(even) td { background: var(--zebra); }
table.t th .minifig { margin-bottom: .8mm; }
.k-A table.t td:first-child, .k-A2 table.t td:first-child { font-weight: 600; }
/* connections */
.conn { display: grid; grid-template-columns: 1fr auto 1fr; gap: 2mm; align-items: center; margin: 1mm 0; }
.ccol { display: flex; flex-direction: column; gap: 1mm; }
.ctl { font-size: .78em; text-transform: uppercase; letter-spacing: .05em; color: var(--muted); font-weight: 600; }
.ccard { border: .7pt solid var(--line); border-left: 1mm solid var(--acc); border-radius: 1.4mm; padding: .7mm 2mm; background: #fff; font-size: .93em; }
.cmid { display: flex; align-items: center; gap: 1mm; color: var(--acc); }
.cmid .me { background: var(--deep); color: #fff; font-weight: 700; border-radius: 50%; min-width: 12mm; height: 12mm; padding: 0 1mm;
            display: flex; align-items: center; justify-content: center; font-size: .95em; text-align: center; }
.rel { display: flex; flex-direction: column; gap: .8mm; margin: 1mm 0; }
.rcard { display: flex; gap: 1.6mm; align-items: flex-start; border: .7pt solid var(--line); border-radius: 1.4mm; padding: .6mm 2mm; color: var(--ink); }
.rcard .ic { color: var(--acc); margin-top: .5mm; flex: 0 0 auto; }
/* exam check */
ol.exq { list-style: none; counter-reset: q; padding: 0; margin: 1mm 0; }
ol.exq li { counter-increment: q; display: flex; gap: 2mm; align-items: flex-start; border: .7pt solid var(--line); border-radius: 1.6mm;
            padding: 1mm 2mm; margin: .9mm 0; background: #fff; }
ol.exq li::before { content: counter(q); flex: 0 0 5.4mm; height: 5.4mm; border-radius: 50%; border: 1.2pt solid #b91c1c; color: #b91c1c;
                    font-weight: 800; display: flex; align-items: center; justify-content: center; font-size: .86em; }
ol.exq .q { flex: 1; }
ol.exq .box { flex: 0 0 3.6mm; height: 3.6mm; border: .8pt solid var(--muted); border-radius: .8mm; margin-top: .6mm; }
/* study sheet */
.sheethead { margin: 0 0 3.2mm; padding-bottom: 2.6mm; border-bottom: 1.4pt solid var(--acc); }
.sheethead .kick { display: flex; align-items: center; gap: 1.6mm; font-size: 7.3pt; font-weight: 700; letter-spacing: .08em;
                   text-transform: uppercase; color: var(--acc); }
.sheethead h1 { font-size: 17pt; line-height: 1.16; margin: 1.4mm 0 1.2mm; color: var(--deep); letter-spacing: -.014em; font-weight: 780; }
.sheethead .lead { color: var(--ink2); font-size: 10pt; margin: 0; }
h2.num { display: flex; align-items: baseline; gap: 1.8mm; font-size: 12.6pt; font-weight: 750; color: var(--deep); margin: 4.6mm 0 1.4mm;
         break-after: avoid; letter-spacing: -.006em; }
h2.secb { display: flex; align-items: center; gap: 1.6mm; font-size: 11.4pt; font-weight: 750; color: var(--deep); margin: 4.2mm 0 1.2mm;
          break-after: avoid; }
h2.secb.minor { font-size: 9.4pt; color: var(--muted); margin-top: 4.6mm; }
h2.secb .ic { color: var(--acc); flex: 0 0 auto; }
h3 { font-size: 10.4pt; margin: 2.6mm 0 .8mm; color: var(--deep); }
h4 { font-size: 9.8pt; margin: 1.8mm 0 .6mm; }
.srcnote { display: flex; gap: 1.8mm; align-items: flex-start; font-size: .86em; color: var(--muted); background: #f6f7f9; border-radius: 1.6mm;
           padding: 1.4mm 2.4mm; margin: 1mm 0 1.6mm; }
.srcnote .ic { color: var(--acc); flex: 0 0 auto; margin-top: .4mm; }
/* callouts */
.co { border-radius: 1.6mm; padding: 2.2mm 3.2mm; margin: 2.2mm 0; background: #f3f4f6; }
.co .chead { display: flex; align-items: center; gap: 1.4mm; font-weight: 750; margin-bottom: .9mm; }
.co .chead .ic { flex: 0 0 auto; }
.co .cbody > :first-child { margin-top: 0; }
.co .cbody > :last-child { margin-bottom: 0; }
.co ul.l, .co ol.l { padding-left: 4.4mm; }
.co-info { background: #fdf5dc; } .co-info .chead { color: #713f12; }
.co-trap { background: #fdf5dc; border-left: 1.1mm solid #d97706; } .co-trap .chead { color: #92400e; }
.co-check { background: #e4f2e8; } .co-check .chead { color: #166534; }
.co-exam { background: #e2ebf6; } .co-exam .chead { color: #1e3a8a; }
.co-key { background: #fef9c3; border: .8pt solid #ca8a04; } .co-key .chead { color: #713f12; }
.co-note .chead { color: var(--ink2); }
/* step cards */
.card { border: .7pt solid #d8e0ea; border-radius: 2mm; padding: 2.4mm 3.2mm 2.2mm; margin: 2.2mm 0; background: #fff; }
.card .chead { display: flex; align-items: center; gap: 2.2mm; font-weight: 750; font-size: 10.6pt; color: var(--ink); margin-bottom: 1.2mm; }
.card .num { flex: 0 0 6.4mm; height: 6.4mm; border-radius: 50%; border: 1.3pt solid #b91c1c; color: #b91c1c; display: flex;
             align-items: center; justify-content: center; font-weight: 800; font-size: 9.8pt; }
.card .cbody { padding-left: 8.6mm; }
.card .cbody > :first-child { margin-top: 0; }
.card .cbody > :last-child { margin-bottom: 0; }
.card.cont .num { opacity: .4; }
/* columns, calculations */
.cols { display: grid; gap: 4.5mm; margin: 1.2mm 0; align-items: start; }
.cols .col > :first-child { margin-top: 0; }
.cols .col > :last-child { margin-bottom: 0; }
.calc { font-family: "SF Mono", Menlo, monospace; font-size: .9em; line-height: 1.62; margin: 1.2mm 0; }
.calc b { font-weight: 800; }
.calc .cm { font-family: -apple-system, "Helvetica Neue", Arial, sans-serif; color: var(--muted); font-size: 1.05em; }
.calc .cgap { height: 1.2mm; }
/* figures */
figure.fig { margin: 2.2mm 0; border: .6pt solid #e5e7eb; border-radius: 2mm; padding: 2.2mm 3mm 1.8mm; background: #fff; break-inside: avoid; }
.card figure.fig, .cols figure.fig, .co figure.fig { border: 0; padding: 0; margin: 1.4mm 0; background: transparent; }
.figt { display: flex; align-items: center; gap: 1.6mm; font-weight: 700; color: var(--deep); font-size: .93em; margin-bottom: 1mm; }
.figsvg { width: 100%; height: auto; display: block; font-family: -apple-system, "Helvetica Neue", Arial, sans-serif; }
figcaption { font-size: .8em; color: var(--muted); margin-top: .9mm; text-align: center; }
.minifig { display: block; margin: 0 auto; max-width: 34mm; }
.minifig svg { width: 100%; height: auto; display: block; }
.cmp { display: grid; grid-template-columns: repeat(auto-fit, minmax(40mm, 1fr)); gap: 2mm; }
.cmpc { border: .7pt solid var(--line); border-top: 1.2mm solid var(--acc); border-radius: 1.6mm; padding: 1.4mm 2.4mm; background: #fff; }
.cmpt { font-weight: 700; color: var(--deep); margin-bottom: .6mm; }
.cmpc ul { margin: 0; padding-left: 4mm; font-size: .93em; }
"""

JS = r"""
(function () {
  var L = JSON.parse(document.getElementById('labels').textContent);
  var book = document.getElementById('book');
  var pages = [], kinds = [], body = null;
  function tpl(id) { var t = document.getElementById(id); return t ? t.innerHTML : ''; }
  function mkPage(kind) {
    var p = document.createElement('div'); p.className = 'page k-' + kind;
    var head = (kind === 'A' || kind === 'D' || kind === 'E') ? tpl('h-big') : tpl('h-' + kind);
    p.innerHTML = head;
    var b = document.createElement('div'); b.className = 'body'; p.appendChild(b);
    var f = document.createElement('div'); f.className = 'foot';
    f.innerHTML = '<span>' + L.foot + '</span><span class="pn"></span>'; p.appendChild(f);
    book.appendChild(p); pages.push(p); kinds.push(kind); body = b; return b;
  }
  function fits(b) { return b.scrollHeight <= b.clientHeight + 1; }
  function kids(id) { var s = document.getElementById(id); return s ? Array.prototype.slice.call(s.children) : []; }
  function isHead(el) { return el && /^H[2-4]$/.test(el.tagName); }
  function cont(kind) { return ({A: 'A2', D: 'D2', E: 'E2'})[kind] || kind; }
  function nextPage(kind) {
    var prev = body; mkPage(cont(kind));
    var last = prev.lastElementChild;
    if (isHead(last) && prev.children.length > 1) body.appendChild(last);
  }
  function shrink(el) {
    var z = 1;
    while (!fits(body) && z > 0.5) { z -= 0.05; el.style.zoom = z; }
  }
  function isList(el) { return /^(UL|OL|TABLE)$/.test(el.tagName) || (el.classList && el.classList.contains('terms')); }
  function isBox(el) {
    if (!el.classList || !el.classList.contains('split')) return false;
    var cb = el.querySelector('.cbody');
    return !!cb && cb.children.length > 1;
  }
  function splitBox(el, kind) {
    var isTable = el.tagName === 'TABLE';
    var rows = isTable ? Array.prototype.slice.call(el.tBodies[0] ? el.tBodies[0].rows : []) : Array.prototype.slice.call(el.children);
    if (rows.length < 2) return false;
    var start = parseInt(el.getAttribute('start') || '1', 10), used = 0;
    function shell() {
      var s = el.cloneNode(false);
      if (isTable) { if (el.tHead) s.appendChild(el.tHead.cloneNode(true)); s.appendChild(document.createElement('tbody')); }
      if (el.tagName === 'OL') s.setAttribute('start', start + used);
      body.appendChild(s); return isTable ? s.tBodies[0] : s;
    }
    var holder = shell(), count = 0;
    rows.forEach(function (r) {
      holder.appendChild(r);
      if (!fits(body)) {
        holder.removeChild(r);
        if (count === 0) { var sh = isTable ? holder.parentNode : holder; sh.parentNode.removeChild(sh); }
        nextPage(kind); holder = shell(); count = 0;
        holder.appendChild(r);
        if (!fits(body)) shrink(r);
      }
      count++; used++;
    });
    return true;
  }
  function splitContainer(el, kind) {
    var cb = el.querySelector('.cbody'), headEl = el.querySelector('.chead');
    var items = Array.prototype.slice.call(cb.children), started = false;
    function shell() {
      var s = el.cloneNode(false);
      if (started) s.classList.add('cont');
      if (headEl) s.appendChild(headEl.cloneNode(true));
      var b2 = document.createElement('div'); b2.className = 'cbody'; s.appendChild(b2);
      body.appendChild(s); return b2;
    }
    var holder = shell(), count = 0;
    items.forEach(function (it) {
      holder.appendChild(it);
      if (!fits(body)) {
        holder.removeChild(it);
        if (count === 0) { var sh = holder.parentNode; sh.parentNode.removeChild(sh); } else { started = true; }
        nextPage(kind); holder = shell(); count = 0;
        holder.appendChild(it);
        if (!fits(body)) shrink(it);
      }
      count++;
    });
    return true;
  }
  function place(el, kind) {
    body.appendChild(el);
    if (fits(body)) return;
    var h = el.getBoundingClientRect().height, full = body.clientHeight;
    body.removeChild(el);
    var big = h > full * 0.3;
    if (big && isList(el) && splitBox(el, kind)) return;
    if (big && isBox(el) && splitContainer(el, kind)) return;
    nextPage(kind);
    body.appendChild(el);
    if (fits(body)) return;
    body.removeChild(el);
    if (isList(el) && splitBox(el, kind)) return;
    if (isBox(el) && splitContainer(el, kind)) return;
    body.appendChild(el);
    shrink(el);
  }
  function flow(items, kind) {
    if (!items.length) return;
    mkPage(kind);
    items.forEach(function (el) { place(el, kind); });
  }
  var mode = document.body.getAttribute('data-mode');
  var deferred = [];
  var a = kids('srcA'), figs = kids('srcF');
  if (mode === 'summary') {
    mkPage('A');
    a.forEach(function (el) { body.appendChild(el); });
    var onA = [];
    figs.forEach(function (fig) { if (fig.getAttribute('data-place') === 'A') { body.appendChild(fig); onA.push(fig); } else deferred.push(fig); });
    while (!fits(body) && onA.length) { var g = onA.pop(); body.removeChild(g); deferred.unshift(g); }
    if (!fits(body)) {
      var fs0 = parseFloat(getComputedStyle(body).fontSize), fs = fs0, min = fs0 * 0.82;
      while (!fits(body) && fs > min) { fs *= 0.97; body.style.fontSize = fs + 'px'; }
      if (!fits(body)) body.style.fontSize = '';
    }
    if (!fits(body)) {
      var rest = [];
      while (!fits(body) && body.children.length > 1) { rest.unshift(body.lastElementChild); body.removeChild(body.lastElementChild); }
      if (isHead(body.lastElementChild)) { rest.unshift(body.lastElementChild); body.removeChild(body.lastElementChild); }
      if (rest.length) { mkPage('A2'); rest.forEach(function (el) { place(el, 'A2'); }); }
    }
    var bItems = kids('srcB');
    var sheetHead = (bItems.length && bItems[0].classList.contains('sheethead')) ? bItems.shift() : null;
    if (deferred.length) {
      var h = document.createElement('h2'); h.className = 'secb'; h.innerHTML = tpl('h-fig'); deferred.unshift(h);
    }
    flow((sheetHead ? [sheetHead] : []).concat(deferred, bItems), 'B');
  } else if (mode === 'exam') {
    flow(a, 'E');
    var r = kids('srcB'); if (figs.length) r = figs.concat(r);
    flow(r, 'Q');
  } else {
    flow(a, 'D');
    if (!body) mkPage('D');
    var rest2 = figs.slice();
    if (rest2.length) { var h2 = document.createElement('h2'); h2.className = 'secb'; h2.innerHTML = tpl('h-fig'); rest2.unshift(h2); }
    rest2.forEach(function (el) { place(el, 'D2'); });
  }
  var aPages = 0;
  pages.forEach(function (p, i) {
    p.querySelector('.pn').textContent = (i + 1) + ' / ' + pages.length;
    if (kinds[i] === 'A' || kinds[i] === 'A2' || kinds[i] === 'E') aPages++;
  });
  window.__info = { pages: pages.length, a_pages: aPages };
  window.__ready = true;
})();
"""


def header_big(kicker, line_parts, subject_icon, acc):
    """First page: kicker in small capitals, then the title line exactly as it is to be copied (parts split by |)."""
    tl = '<i>|</i>'.join(
        ('<span class="lab">%s</span>' % esc(p)) if k == 1 and len(line_parts) == 4 else "<span>%s</span>" % esc(p)
        for k, p in enumerate(line_parts))
    return ('<div class="hbig"><div class="kicker">%s<span>%s</span></div><div class="tl">%s</div></div>'
            % (icon(subject_icon, "3.8mm", "currentColor", 2), esc(kicker), tl))


def header_small(left_bold, left_rest, right):
    return ('<div class="hsmall"><span class="ttl"><b>%s</b> · %s</span><span class="sec">%s</span></div>'
            % (esc(left_bold), esc(left_rest), esc(right)))


def page_html(mode, lang, cfg, slug, title_parts, kicker, small_title, parts, figs, foot):
    acc, tint = colours(cfg, slug)
    L = LABELS[lang]
    subj = dict((s["slug"], s) for s in cfg["subjects"]).get(slug, {"name": slug, "short": slug})
    icon_name = slug if slug in ICON else "default"
    small = {
        "A2": header_small(subj.get("short") or subj["name"], small_title, L["paper2"]),
        "D2": header_small(subj.get("short") or subj["name"], small_title, L["overview_file"]),
        "E2": header_small(subj.get("short") or subj["name"], small_title, L["examA"]),
        "Q": header_small(subj.get("short") or subj["name"], small_title, L["examB"]),
    }
    templates = '<template id="h-big">%s</template>' % header_big(kicker, title_parts, icon_name, acc)
    for k, v in small.items():
        templates += '<template id="h-%s">%s</template>' % (k, v)
    templates += '<template id="h-fig">%s<span>%s</span></template>' % (icon("figures", "3.8mm"), esc(L["figures"]))
    labels = json.dumps({"page": L["page"], "foot": esc(foot)}, ensure_ascii=False)
    src = '<div id="src"><div id="srcA">%s</div><div id="srcB">%s</div><div id="srcF">%s</div></div>' % (
        "".join(parts[0]), "".join(parts[1]), "".join(figs))
    return ('<!doctype html><html lang="%s"><head><meta charset="utf-8"><title>%s</title><style>%s:root{--acc:%s;--tint:%s;--deep:%s}</style></head>'
            '<body data-mode="%s">%s<script type="application/json" id="labels">%s</script>%s<div id="book"></div><script>%s</script></body></html>'
            % (lang, esc(small_title), CSS, acc, tint, deep(acc), mode, templates, labels.replace("<", "\\u003c"), src, JS))


# ---------------------------------------------------------------- documents

def title_line(part_a):
    for line in (part_a or "").splitlines():
        s = line.strip()
        if s:
            m = re.fullmatch(r"\*\*(.+)\*\*", s)
            return [p.strip() for p in m.group(1).split("|")] if m else None
    return None


def load_figures(hub, slug):
    path = os.path.join(hub, "subjects", slug, "figures.json")
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError) as e:
        if os.path.exists(path):
            sys.stderr.write("figures.json of %s is not valid JSON: %s\n" % (slug, e))
        return {}


def summary_doc(hub, cfg, m, lang, build=True):
    """(HTML, hash) for one summary in one language; (None, None) if that language file is missing.
    With build=False only the hash is computed (HTML is "")."""
    rel = m["summary"] if lang == "en" else m["summary"][:-3] + ".de.md"
    path = os.path.join(hub, rel)
    if not os.path.exists(path):
        return None, None
    with open(path, encoding="utf-8") as f:
        md = f.read()
    slug = m["subject"]
    acc, tint = colours(cfg, slug)
    title = (m.get("title_de") if lang == "de" and m.get("title_de") else m.get("title")) or ""
    name = os.path.basename(m["summary"])[:-3]
    figs_spec = load_figures(hub, slug).get(name, [])
    subj = dict((s["slug"], s) for s in cfg["subjects"]).get(slug, {"name": slug})
    key = hashlib.sha256(json.dumps([TEMPLATE_VERSION, md, figs_spec, subj["name"], m.get("label"), title, acc], ensure_ascii=False).encode("utf-8")).hexdigest()
    if not build:
        return "", key
    pa, pb = dashboard.split_parts(md)
    parts_line = title_line(pa) or [m.get("label", ""), m.get("title", "")]
    me = m.get("label") or "•"
    CTX.update(lang=lang, acc=acc, tint=tint, figs={f["id"]: f for f in figs_spec if f.get("id")}, used=set())
    a_els = part_a_elements(parse_blocks(pa if pa is not None else md), lang, me)
    kick_subject = parts_line[0] if lang == "de" and len(parts_line) == 4 else subj["name"]  # German name from the title line
    head = {"kicker": "%s · %s · %s" % (kick_subject, m.get("label") or "", LABELS[lang]["sheet"]), "title": title}
    b_els = part_b_elements(parse_blocks(pb or ""), lang, head=head) if (pb or "").strip() else []
    figs = [figure_html(f, lang, acc, tint) for f in figs_spec if not (f.get("id") and f["id"] in CTX["used"])]
    small = "%s · %s" % (m.get("label") or "", title)
    foot = "%s · %s" % (kick_subject, small)
    page = page_html("summary", lang, cfg, slug, parts_line, "%s · %s" % (kick_subject, LABELS[lang]["paper"]),
                     small, (a_els, b_els), [f for f in figs if f], foot)
    return page, key


def subject_doc(hub, cfg, slug, which, lang, build=True):
    """MASTER or EXAM of a subject: (HTML, hash), (None, None) if missing, ("", hash) with build=False."""
    base = "MASTER" if which == "master" else "EXAM"
    rel = "subjects/%s/%s%s.md" % (slug, base, "" if lang == "en" else ".de")
    path = os.path.join(hub, rel)
    if not os.path.exists(path):
        return None, None
    with open(path, encoding="utf-8") as f:
        md = f.read()
    acc, tint = colours(cfg, slug)
    subj = dict((s["slug"], s) for s in cfg["subjects"]).get(slug, {"name": slug})
    L = LABELS[lang]
    figs_spec = load_figures(hub, slug).get(base, [])
    key = hashlib.sha256(json.dumps([TEMPLATE_VERSION, md, figs_spec, subj["name"], acc], ensure_ascii=False).encode("utf-8")).hexdigest()
    if not build:
        return "", key
    CTX.update(lang=lang, acc=acc, tint=tint, figs={f["id"]: f for f in figs_spec if f.get("id")}, used=set())
    figs = []
    if which == "master":
        blocks = parse_blocks(md)
        h1 = next((b["text"] for b in blocks if b["t"] == "h" and b["level"] == 1), subj["name"])
        blocks = [b for b in blocks if not (b["t"] == "h" and b["level"] == 1)]
        meta = ""
        if blocks and blocks[0]["t"] == "p":
            meta = blocks.pop(0)["text"]
        els = []
        if meta:
            els.append('<div class="srcnote">%s<span>%s</span></div>' % (icon("source", "3.6mm"), inline(meta)))
        els += part_b_elements(blocks, lang)
        figs = [figure_html(f, lang, acc, tint) for f in figs_spec if not (f.get("id") and f["id"] in CTX["used"])]
        parts_line = [h1]
        page = page_html("doc", lang, cfg, slug, parts_line, "%s · %s" % (subj["name"], L["overview"]),
                         L["overview_file"], (els, []), [f for f in figs if f], "%s · %s" % (subj["name"], L["overview_file"]))
    else:
        pa, pb = dashboard.split_parts(md)
        parts_line = title_line(pa) or [subj["name"], L["exam_file"]]
        a_els = part_a_elements(parse_blocks(pa if pa is not None else md), lang, L["exam_file"])
        b_els = part_b_elements(parse_blocks(pb or ""), lang)
        figs = [figure_html(f, lang, acc, tint) for f in figs_spec if not (f.get("id") and f["id"] in CTX["used"])]
        page = page_html("exam", lang, cfg, slug, parts_line, "%s · %s" % (subj["name"], L["examA"]),
                         L["exam_file"], (a_els, b_els), [f for f in figs if f], "%s · %s" % (subj["name"], L["exam_file"]))
    return page, key


# ---------------------------------------------------------------- library paths

def clean_name(s, limit=80):
    s = re.sub(r"[/:\\]", " - ", str(s))
    s = re.sub(r"[\x00-\x1f*?\"<>|]", "", s)
    s = re.sub(r"\s+", " ", s).strip(" .")
    if len(s) > limit:
        s = s[:limit].rsplit(" ", 1)[0].rstrip(" ,-–")
    return s


def subject_folder(cfg, slug):
    slugs = [s["slug"] for s in cfg["subjects"]]
    i = slugs.index(slug) + 1 if slug in slugs else 99
    name = dict((s["slug"], s["name"]) for s in cfg["subjects"]).get(slug, slug)
    return "%02d %s" % (i, clean_name(name, 60))


def fmt_date(iso):
    try:
        return datetime.date.fromisoformat(iso).strftime("%d.%m.%Y")
    except (TypeError, ValueError):
        return ""


def library_layout(cfg, tr):
    """{key: {lang: relative pdf path under _study-hub}} in a neat, sortable order."""
    out = {}
    order = {s["slug"]: i for i, s in enumerate(cfg["subjects"])}
    by_subject = {}
    for mid, m in tr["materials"].items():
        by_subject.setdefault(m["subject"], []).append((mid, m))
    for slug in sorted(set(list(by_subject) + [s["slug"] for s in cfg["subjects"]]), key=lambda s: order.get(s, 999)):
        folder = subject_folder(cfg, slug)
        items = sorted(by_subject.get(slug, []), key=lambda x: (x[1].get("order", 0), x[1].get("label") or "", x[0]))
        for k, (mid, m) in enumerate(items, 1):
            paths = {}
            for lang in ("en", "de"):
                title = m.get("title_de") if lang == "de" and m.get("title_de") else m.get("title")
                date = fmt_date(m.get("date"))
                name = "%02d %s - %s%s.pdf" % (k, clean_name(m.get("label") or "", 12), clean_name(title or mid, 70),
                                               (" (%s)" % date) if date else "")
                sub = LABELS[lang]["lang_folder"]
                paths[lang] = "pdf/%s/%s%s" % (folder, (sub + "/") if sub else "", name)
            out[mid] = paths
        for key, label in (("master:%s" % slug, "overview_file"), ("exam:%s" % slug, "exam_file"), ("all:%s" % slug, "all_file")):
            prefix = {"overview_file": "00", "exam_file": "98", "all_file": "99"}[label]
            paths = {}
            for lang in ("en", "de"):
                sub = LABELS[lang]["lang_folder"]
                paths[lang] = "pdf/%s/%s%s %s.pdf" % (folder, (sub + "/") if sub else "", prefix, LABELS[lang][label])
            out[key] = paths
    return out


# ---------------------------------------------------------------- printing

def tool_path(hub):
    src = os.path.join(hub, "scripts", "htmltopdf.swift")
    out = os.path.join(hub, "cache.nosync", "bin", "htmltopdf")
    if os.path.exists(out) and os.path.getmtime(out) >= os.path.getmtime(src):
        return out
    os.makedirs(os.path.dirname(out), exist_ok=True)
    swiftc = shutil.which("swiftc")
    if not swiftc:
        raise RuntimeError("swiftc was not found. Install the Xcode command line tools: xcode-select --install")
    sys.stdout.write("Building the PDF tool (only once, about 30 seconds)...\n")
    sys.stdout.flush()
    r = subprocess.run([swiftc, "-O", src, "-o", out], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError("Could not build the PDF tool:\n" + r.stderr[-2000:])
    return out


def print_pdfs(hub, jobs):
    """jobs: [(html_text, out_abs_path)] -> {out_path: info dict}; raises on tool problems."""
    if not jobs:
        return {}
    tool = tool_path(hub)
    work = os.path.join(hub, "cache.nosync", "render")
    os.makedirs(work, exist_ok=True)
    args, tmp_out = [tool, work], {}
    for k, (page, out) in enumerate(jobs):
        hp = os.path.join(work, "doc%03d.html" % k)
        with open(hp, "w", encoding="utf-8") as f:
            f.write(page)
        tp = os.path.join(work, "doc%03d.pdf" % k)
        args += [hp, tp]
        tmp_out[tp] = out
    r = subprocess.run(args, capture_output=True, text=True, timeout=60 + 20 * len(jobs))
    results = {}
    for line in r.stdout.splitlines():
        if line.startswith("ok "):
            tp = line[3:].strip()
            if tp in tmp_out:
                final = tmp_out[tp]
                os.makedirs(os.path.dirname(final), exist_ok=True)
                write_in_place(tp, final)
                results[final] = pdf_info(final)
    errs = [l for l in r.stderr.splitlines() if "failed" in l or "warning" in l]
    for e in errs:
        sys.stderr.write("   " + e + "\n")
    return results


def write_in_place(src, dst):
    """Overwrite the existing file's content instead of replacing the file: iCloud Drive then sees an edit,
    not a new file, and does not create conflict copies ("name 2.pdf")."""
    with open(src, "rb") as f:
        data = f.read()
    with open(dst, "wb") as f:
        f.write(data)
    os.remove(src)


def pdf_info(path):
    try:
        from pypdf import PdfReader
        return {"pages": len(PdfReader(path).pages)}
    except Exception:
        return {"pages": None}


def a_pages_from(path):
    """Number of paper-version pages: pages whose text starts with the big header (until 'Details')."""
    try:
        from pypdf import PdfReader
        r = PdfReader(path)
        n = 0
        for p in r.pages:
            t = (p.extract_text() or "")[:400]
            if n == 0 or "continued" in t or "Fortsetzung" in t:
                n += 1
            else:
                break
        return max(1, n)
    except Exception:
        return 1


# ---------------------------------------------------------------- the whole library

def manifest_path(hub):
    return os.path.join(hub, "pdf", "index.json")


def load_manifest(hub):
    try:
        with open(manifest_path(hub), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {"items": {}}


def save_manifest(hub, man):
    os.makedirs(os.path.dirname(manifest_path(hub)), exist_ok=True)
    tmp = manifest_path(hub) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(man, f, ensure_ascii=False, indent=1, sort_keys=True)
    os.replace(tmp, manifest_path(hub))


def render_library(hub, cfg, tr, force=False, only=None, quiet=False):
    """Render every summary, overview and exam sheet whose content changed. Returns a short report dict."""
    man = load_manifest(hub)
    items = man.setdefault("items", {})
    layout = library_layout(cfg, tr)
    jobs, meta = [], []
    wanted = set(only) if only else None
    for key, paths in layout.items():
        if wanted and key not in wanted and not any(key.endswith(":" + w) for w in wanted):
            continue
        kind, _, rest = key.partition(":")
        for lang in ("en", "de"):
            if key.startswith("all:"):
                continue
            if kind in ("master", "exam") and rest:
                make = lambda build: subject_doc(hub, cfg, rest, kind, lang, build)
            else:
                m = tr["materials"].get(key)
                if not m:
                    continue
                make = lambda build, m=m: summary_doc(hub, cfg, m, lang, build)
            page, h = make(False)
            old = items.get(key, {}).get(lang)
            target = os.path.join(hub, paths[lang])
            if page is None:
                if old and os.path.exists(os.path.join(hub, old["path"])):
                    os.remove(os.path.join(hub, old["path"]))
                items.get(key, {}).pop(lang, None)
                continue
            if old and old.get("hash") == h and not force:
                oldp = os.path.join(hub, old["path"])
                if os.path.exists(oldp):
                    if old["path"] != paths[lang]:
                        os.makedirs(os.path.dirname(target), exist_ok=True)
                        os.replace(oldp, target)
                        old["path"] = paths[lang]
                    continue
            page, h = make(True)
            jobs.append((page, target))
            meta.append((key, lang, h, old))
    done = {}
    if jobs:
        if not quiet:
            print("Rendering %d PDF(s)..." % len(jobs))
            sys.stdout.flush()
        for start in range(0, len(jobs), 40):
            done.update(print_pdfs(hub, jobs[start:start + 40]))
    rendered = failed = 0
    changed_subjects = set()
    for (page, target), (key, lang, h, old) in zip(jobs, meta):
        if target in done:
            rel = os.path.relpath(target, hub)
            if old and old.get("path") != rel and os.path.exists(os.path.join(hub, old["path"])):
                os.remove(os.path.join(hub, old["path"]))
            entry = {"path": rel, "hash": h, "pages": done[target].get("pages"), "rendered": datetime.datetime.now().strftime("%Y-%m-%d %H:%M")}
            if not key.startswith(("master:", "exam:")):
                entry["a_pages"] = a_pages_from(target)
            items.setdefault(key, {})[lang] = entry
            rendered += 1
            changed_subjects.add(key.split(":", 1)[1] if ":" in key else tr["materials"][key]["subject"])
        else:
            failed += 1
    # drop PDFs of summaries that no longer exist
    for key in list(items):
        if key.startswith("all:"):
            continue
        if key not in layout:
            for lang, e in items[key].items():
                p = os.path.join(hub, e.get("path", ""))
                if os.path.isfile(p):
                    os.remove(p)
            del items[key]
            changed_subjects.add(key.split(":", 1)[1] if ":" in key else key.split("/")[0])
    # "All paper versions" per subject: page 1 (and continuation) of every summary in chapter order
    for s in cfg["subjects"]:
        slug = s["slug"]
        key = "all:" + slug
        if slug not in changed_subjects and items.get(key) and not force:
            if all(os.path.exists(os.path.join(hub, e["path"])) for e in items[key].values()):
                continue
        build_all_paper(hub, cfg, tr, slug, layout, items)
    save_manifest(hub, man)
    remove_conflict_copies(os.path.join(hub, "pdf"))
    remove_empty_dirs(os.path.join(hub, "pdf"))
    return {"rendered": rendered, "failed": failed, "jobs": len(jobs)}


def remove_conflict_copies(root):
    """iCloud Drive may keep 'name 2.pdf' copies of replaced files; the library only keeps 'name.pdf'."""
    import unicodedata
    for dirpath, dirnames, filenames in os.walk(root):
        names = set(unicodedata.normalize("NFC", f) for f in filenames)
        for f in filenames:
            m = re.match(r"^(.*) \d+\.(pdf|json)$", unicodedata.normalize("NFC", f))
            if m and ("%s.%s" % (m.group(1), m.group(2))) in names:
                try:
                    os.remove(os.path.join(dirpath, f))
                except OSError:
                    pass


def build_all_paper(hub, cfg, tr, slug, layout, items):
    try:
        from pypdf import PdfReader, PdfWriter
    except ImportError:
        return
    mids = [mid for mid, m in sorted(tr["materials"].items(), key=lambda x: (x[1].get("order", 0), x[0])) if m["subject"] == slug]
    key = "all:" + slug
    for lang in ("en", "de"):
        w = PdfWriter()
        n = 0
        for mid in mids:
            e = items.get(mid, {}).get(lang)
            if not e:
                continue
            p = os.path.join(hub, e["path"])
            if not os.path.exists(p):
                continue
            r = PdfReader(p)
            for k in range(min(e.get("a_pages", 1), len(r.pages))):
                w.add_page(r.pages[k])
                n += 1
        target = os.path.join(hub, layout[key][lang])
        old = items.get(key, {}).get(lang)
        if old and old.get("path") != layout[key][lang] and os.path.exists(os.path.join(hub, old["path"])):
            os.remove(os.path.join(hub, old["path"]))
        if not n:
            if os.path.exists(target):
                os.remove(target)
            items.get(key, {}).pop(lang, None)
            continue
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with open(target, "wb") as f:
            w.write(f)
        items.setdefault(key, {})[lang] = {"path": layout[key][lang], "pages": n, "hash": None,
                                           "rendered": datetime.datetime.now().strftime("%Y-%m-%d %H:%M")}


def remove_empty_dirs(root):
    for dirpath, dirnames, filenames in os.walk(root, topdown=False):
        if dirpath == root:
            continue
        real = [f for f in os.listdir(dirpath) if f != ".DS_Store"]
        if not real:
            try:
                for f in os.listdir(dirpath):
                    os.remove(os.path.join(dirpath, f))
                os.rmdir(dirpath)
            except OSError:
                pass
