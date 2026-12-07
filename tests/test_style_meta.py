"""Tests for skills/job-hunt/scripts/style_meta.py.

Run from the repo root:
    python3 -m unittest discover -s tests -v
"""

import importlib.util
import unittest
from pathlib import Path

SCRIPT = (Path(__file__).resolve().parent.parent
          / "skills" / "job-hunt" / "scripts" / "style_meta.py")

_spec = importlib.util.spec_from_file_location("style_meta", SCRIPT)
sm = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sm)

META, AUDIT = "t.meta", "t.audit"
LINK = "https://example.com"

# (text, named style, bullet, link on the first n characters)
META_ROWS = [
    ("Summary of Company", "HEADING_2", False, 0),
    ("Acme Robotics builds warehouse robots.", "NORMAL_TEXT", False, 0),
    ("HQ: Portland, OR.", "NORMAL_TEXT", True, 0),
    ("Notable History", "HEADING_2", False, 0),
    ("Private and growing; no layoffs reported.", "NORMAL_TEXT", False, 0),
    ("2015: Founded in a garage.", "NORMAL_TEXT", True, 0),
    ("Products", "HEADING_2", False, 0),
    ("One product.", "NORMAL_TEXT", False, 0),
    ("Picker (core): picks boxes.", "NORMAL_TEXT", True, 0),
    ("Robo: The Sequel (digital): a game.", "NORMAL_TEXT", True, 0),
    ("Competitors", "HEADING_2", False, 0),
    ("A niche challenger.", "NORMAL_TEXT", False, 0),
    ("Globex: much bigger.", "NORMAL_TEXT", True, 6),
    ("Roles Considering", "HEADING_2", False, 0),
    ("Staff Engineer is the best fit.", "NORMAL_TEXT", False, 0),
    ("Staff Engineer — remote · a good fit", "NORMAL_TEXT", True, 14),
    ("A closing note that is not a callout.", "NORMAL_TEXT", False, 0),
]

AUDIT_ROWS = [
    ("Run", "HEADING_2", False, 0),
    ("Date: 2026-01-01", "NORMAL_TEXT", True, 0),
    ("Company & history", "HEADING_2", False, 0),
    ("Searches", "HEADING_3", False, 0),
    ("acme robotics funding", "NORMAL_TEXT", True, 0),
    ("A plain paragraph right after a heading.", "NORMAL_TEXT", False, 0),
]


def body(rows):
    content, index = [{"sectionBreak": {}, "endIndex": 1}], 1
    for text, style, bullet, link_n in rows:
        start = index
        parts = [text[:link_n], text[link_n:]] if link_n else [text]
        parts[-1] += "\n"
        elements = []
        for n, part in enumerate(parts):
            ts = {"link": {"url": LINK}} if link_n and n == 0 else {}
            end = index + sm.u16len(part)
            elements.append({"startIndex": index, "endIndex": end,
                             "textRun": {"content": part, "textStyle": ts}})
            index = end
        para = {"elements": elements, "paragraphStyle": {"namedStyleType": style}}
        if bullet:
            para["bullet"] = {"listId": "l1"}
        content.append({"startIndex": start, "endIndex": index, "paragraph": para})
    return content


def make_doc():
    return {"content": {"tabs": [
        {"tabProperties": {"tabId": META, "title": "Meta"}, "documentTab": {"body": {"content": body(META_ROWS)}}},
        {"tabProperties": {"tabId": AUDIT, "title": "Audit"}, "documentTab": {"body": {"content": body(AUDIT_ROWS)}}},
    ]}}


def text_of(rng, doc):
    tab = next(t for t in doc["content"]["tabs"] if t["tabProperties"]["tabId"] == rng["tabId"])
    out = []
    for el in tab["documentTab"]["body"]["content"]:
        for e in el.get("paragraph", {}).get("elements", []):
            units = e["textRun"]["content"].encode("utf-16-le")
            for i in range(len(units) // 2):
                if rng["startIndex"] <= e["startIndex"] + i < rng["endIndex"]:
                    out.append(units[i * 2:i * 2 + 2].decode("utf-16-le"))
    return "".join(out)


class TestClassify(unittest.TestCase):
    def roles(self, rows, callouts):
        paras = sm.read_paragraphs(body(rows))
        return {p["text"]: r for p, r in zip(paras, sm.classify(paras, callouts))}

    def test_meta_takeaways_are_callouts(self):
        roles = self.roles(META_ROWS, callouts=True)
        for text in ("Acme Robotics builds warehouse robots.", "Private and growing; no layoffs reported.",
                     "One product.", "A niche challenger.", "Staff Engineer is the best fit."):
            self.assertEqual(roles[text], "callout")

    def test_only_the_first_paragraph_is_a_callout(self):
        self.assertEqual(self.roles(META_ROWS, True)["A closing note that is not a callout."], "body")

    def test_audit_has_no_callouts(self):
        roles = self.roles(AUDIT_ROWS, callouts=False)
        self.assertEqual(roles["A plain paragraph right after a heading."], "body")
        self.assertEqual(roles["Searches"], "h3")
        self.assertEqual(roles["Run"], "h2")


class TestRequests(unittest.TestCase):
    def setUp(self):
        self.doc = make_doc()
        self.reqs = sm.build_requests(self.doc)

    def kind(self, k, tab=None):
        out = [r[k] for r in self.reqs if k in r]
        if tab:
            out = [b for b in out if b.get("tabId", b.get("range", {}).get("tabId")) == tab]
        return out

    def test_only_formatting(self):
        for r in self.reqs:
            self.assertEqual(len(r), 1)
            self.assertIn(next(iter(r)), {"updateDocumentStyle", "updateTextStyle", "updateParagraphStyle"})

    def test_every_tab_styled(self):
        self.assertEqual({d["tabId"] for d in self.kind("updateDocumentStyle")}, {META, AUDIT})

    def test_callouts_shaded_in_meta_only(self):
        shaded = [p for p in self.kind("updateParagraphStyle") if "shading" in p["paragraphStyle"]]
        self.assertEqual({p["range"]["tabId"] for p in shaded}, {META})
        self.assertEqual(len(shaded), 5)

    def test_labels_and_leading_links_bold_in_meta(self):
        bold = {text_of(t["range"], self.doc) for t in self.kind("updateTextStyle", META)
                if t["fields"] == "bold"}
        self.assertEqual(bold, {"HQ:", "2015:", "Picker (core):", "Robo: The Sequel (digital):", "Globex:",
                                "Staff Engineer"})

    def test_audit_labels_left_alone(self):
        self.assertFalse([t for t in self.kind("updateTextStyle", AUDIT) if t["fields"] == "bold"])

    def test_baseline_keeps_bold_and_links(self):
        base = self.kind("updateTextStyle")[0]
        self.assertNotIn("bold", base["fields"])
        self.assertNotIn("link", base["fields"])
        self.assertNotIn("foregroundColor", base["fields"])

    def test_headings(self):
        h2 = {text_of(p["range"], self.doc).strip() for p in self.kind("updateParagraphStyle")
              if "borderBottom" in p["paragraphStyle"] and "shading" not in p["paragraphStyle"]}
        self.assertEqual(h2, {"Summary of Company", "Notable History", "Products", "Competitors",
                              "Roles Considering", "Run", "Company & history"})

    def test_text_styles_skip_newlines(self):
        for t in self.kind("updateTextStyle"):
            if t["fields"].startswith("weightedFontFamily"):
                continue  # the whole-tab baseline
            self.assertNotIn("\n", text_of(t["range"], self.doc))

    def test_bullet_runs_merged(self):
        tight = [p for p in self.kind("updateParagraphStyle", AUDIT) if p["fields"] == "spaceBelow"]
        self.assertEqual([text_of(p["range"], self.doc) for p in tight],
                         ["Date: 2026-01-01\n", "acme robotics funding\n"])

    def test_bare_document(self):
        doc = {"body": {"content": body(META_ROWS[:3])}}
        self.assertTrue(any("shading" in r.get("updateParagraphStyle", {}).get("paragraphStyle", {})
                            for r in sm.build_requests(doc)))

    def test_empty_doc(self):
        self.assertEqual(sm.build_requests({"body": {"content": []}}), [])


if __name__ == "__main__":
    unittest.main()
