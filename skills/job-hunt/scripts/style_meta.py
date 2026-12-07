#!/usr/bin/env python3
"""Style a Meta doc so it's easy to skim: clear sections, a callout per takeaway.

The Meta doc is uploaded as HTML (Meta tab) and written with md_to_docs.py
(Audit tab), which leaves Google Docs' plain defaults: no space between
paragraphs and headings that barely stand out. This script reads the doc and
prints the Docs API requests that style every tab. It changes formatting only,
never text, so it's safe to run again on a doc the user has edited.

In the Meta tab, the first plain paragraph under each section heading is the
section's takeaway (see ../templates/meta.md), shown as a shaded callout.
There, a bullet that opens with a short label such as "2015:" or "HQ:", or
with a link, leads with it in bold. Every tab gets the same fonts, headings
and spacing.

Usage:
    style_meta.py doc.json > requests.json

doc.json is the output of the Docs connector's read_doc. Pass the JSON it
prints as the `requests` of one update_doc call, unchanged.
"""

import argparse
import json
import re
import sys

FONT = "Lato"
BODY_PT = 11
H2_PT = 15
H3_PT = 12
MARGIN_PT = 54  # 0.75 inch
LINE_SPACING = 115  # percent

INK = "#202124"
ACCENT = "#0f5c6e"  # deep teal
RULE = "#c5dce1"
CALLOUT_BG = "#eaf3f5"

# A short label at the start of a bullet, up to its colon: "2015:", "HQ:".
# Greedy, so a label with a colon inside ("Robo: The Sequel (digital):")
# runs to its last colon within the first 45 characters.
LABEL = re.compile(r"^[^\[\]]{1,45}:(?=\s)")


def u16len(s: str) -> int:
    return len(s.encode("utf-16-le")) // 2


def rgb(hex_color: str) -> dict:
    h = hex_color.lstrip("#")
    r, g, b = (round(int(h[i:i + 2], 16) / 255, 3) for i in (0, 2, 4))
    return {"color": {"rgbColor": {"red": r, "green": g, "blue": b}}}


def pt(n) -> dict:
    return {"magnitude": n, "unit": "PT"}


def tabs_of(data: dict) -> list:
    """Return [(tab id, title, body content)] from read_doc output."""
    doc = data.get("content", data)
    out = []

    def walk(tabs):
        for tab in tabs:
            props = tab.get("tabProperties", {})
            out.append((props.get("tabId"), props.get("title", ""),
                        tab["documentTab"]["body"]["content"]))
            walk(tab.get("childTabs", []))

    if doc.get("tabs"):
        walk(doc["tabs"])
    else:
        out.append((None, "", doc["body"]["content"]))
    return out


def read_paragraphs(body: list) -> list:
    paras = []
    for el in body:
        p = el.get("paragraph")
        if not p:
            continue
        runs = [e for e in p.get("elements", []) if "textRun" in e]
        text = "".join(r["textRun"]["content"] for r in runs).rstrip("\n")
        first = next((r for r in runs if r["textRun"]["content"].strip()), None)
        paras.append({
            "start": el["startIndex"],
            "end": el["endIndex"],
            "text": text,
            "style": p.get("paragraphStyle", {}).get("namedStyleType", "NORMAL_TEXT"),
            "bullet": "bullet" in p,
            "first_link": (first["startIndex"], first["endIndex"])
            if first and first["textRun"].get("textStyle", {}).get("link") else None,
        })
    return paras


def classify(paras: list, callouts: bool) -> list:
    """Give each paragraph a role: h2, h3, callout, bullet, body, or None if empty."""
    roles, after_h2 = [], False
    for p in paras:
        if not p["text"].strip():
            roles.append(None)
            continue
        if p["style"] in ("HEADING_1", "HEADING_2", "TITLE"):
            role, after_h2 = "h2", True
        elif p["style"].startswith("HEADING"):
            role, after_h2 = "h3", False
        elif p["bullet"]:
            role, after_h2 = "bullet", False
        elif callouts and after_h2:
            role, after_h2 = "callout", False
        else:
            role = "body"
        roles.append(role)
    return roles


def text_style(start, end, tab, fields, **style):
    if end <= start:
        return None
    return {"updateTextStyle": {
        "range": {"startIndex": start, "endIndex": end, "tabId": tab},
        "textStyle": style, "fields": fields}}


def para_style(start, end, tab, fields, **style):
    return {"updateParagraphStyle": {
        "range": {"startIndex": start, "endIndex": end, "tabId": tab},
        "paragraphStyle": style, "fields": fields}}


def border(color, width, padding):
    return {"color": rgb(color), "width": pt(width), "padding": pt(padding), "dashStyle": "SOLID"}


def style_tab(tab: str, paras: list, callouts: bool) -> list:
    if not paras:
        return []
    roles = classify(paras, callouts)
    first, last = paras[0]["start"], paras[-1]["end"]
    reqs = [{"updateDocumentStyle": {
        "documentStyle": {k: pt(MARGIN_PT) for k in ("marginTop", "marginBottom", "marginLeft", "marginRight")},
        "fields": "marginTop,marginBottom,marginLeft,marginRight",
        "tabId": tab}}]
    # Baseline. Leaves bold and links alone, so **bold** and link colors survive.
    reqs.append(text_style(first, last - 1, tab, "weightedFontFamily,fontSize",
                           weightedFontFamily={"fontFamily": FONT, "weight": 400}, fontSize=pt(BODY_PT)))
    reqs.append(para_style(first, last, tab, "lineSpacing,spaceAbove,spaceBelow",
                           lineSpacing=LINE_SPACING, spaceAbove=pt(0), spaceBelow=pt(6)))

    # Bullets sit a little tighter than paragraphs. One request per run of bullets.
    run = None
    for p, role in zip(paras + [None], roles + [None]):
        if role == "bullet":
            run = (run[0] if run else p["start"], p["end"])
            continue
        if run:
            reqs.append(para_style(run[0], run[1], tab, "spaceBelow", spaceBelow=pt(3)))
            run = None

    prev = None
    for p, role in zip(paras, roles):
        s, e = p["start"], p["end"]
        te = e - 1  # text styles stop before the paragraph's newline
        if role == "h2":
            reqs.append(text_style(s, te, tab, "fontSize,bold,foregroundColor",
                                   fontSize=pt(H2_PT), bold=True, foregroundColor=rgb(ACCENT)))
            reqs.append(para_style(s, e, tab, "spaceAbove,spaceBelow,keepWithNext,borderBottom",
                                   spaceAbove=pt(6 if prev is None else 22), spaceBelow=pt(8),
                                   keepWithNext=True, borderBottom=border(RULE, 1, 3)))
        elif role == "h3":
            reqs.append(text_style(s, te, tab, "fontSize,bold,foregroundColor",
                                   fontSize=pt(H3_PT), bold=True, foregroundColor=rgb(INK)))
            reqs.append(para_style(s, e, tab, "spaceAbove,spaceBelow,keepWithNext",
                                   spaceAbove=pt(14), spaceBelow=pt(4), keepWithNext=True))
        elif role == "callout":
            # Borders in the shading color pad the box; the left one is the accent bar.
            reqs.append(para_style(s, e, tab, "shading,borderLeft,borderTop,borderBottom,borderRight,spaceBelow",
                                   shading={"backgroundColor": rgb(CALLOUT_BG)},
                                   borderLeft=border(ACCENT, 3, 8),
                                   borderTop=border(CALLOUT_BG, 1, 6),
                                   borderBottom=border(CALLOUT_BG, 1, 6),
                                   borderRight=border(CALLOUT_BG, 1, 8),
                                   spaceBelow=pt(10)))
        elif role == "bullet" and callouts:
            # Meta tab only: the Audit tab marks its own labels with **bold**.
            m = LABEL.match(p["text"])
            if m:
                reqs.append(text_style(s, s + u16len(m.group(0)), tab, "bold", bold=True))
            elif p["first_link"] and p["first_link"][0] == s:
                # A bullet that opens with a link (a competitor, a role) leads with it in bold.
                reqs.append(text_style(s, min(p["first_link"][1], te), tab, "bold", bold=True))
        if role:
            prev = role
    return [r for r in reqs if r]


def build_requests(data: dict) -> list:
    """Requests for every tab. Callouts only in the first tab, the Meta tab."""
    reqs = []
    for n, (tab, _title, body) in enumerate(tabs_of(data)):
        reqs.extend(style_tab(tab, read_paragraphs(body), callouts=(n == 0)))
    return reqs


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("doc", help="read_doc output, as a JSON file")
    args = ap.parse_args(argv)
    with open(args.doc, encoding="utf-8") as f:
        data = json.load(f)
    json.dump(build_requests(data), sys.stdout, separators=(",", ":"))
    print()


if __name__ == "__main__":
    main()
