"""Build the final group report PDF without API calls.

Combines docs/GROUP_REPORT_ABHINAV.md (Tasks 1, 2, 3, 6, 7, responsible use,
verification, AI appendix) with Sarah's pages from docs/SARAH_REPORT_SECTIONS.md
(architecture, sources, Tasks 4, 5, 8, runtime prompts).
Run from the repository root: python scripts/build_group_report.py
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_sarah_report as sbr
from build_sarah_report import common
from reportlab.platypus import BaseDocTemplate, Frame, PageTemplate, PageBreak, KeepInFrame

ROOT = Path(__file__).resolve().parents[1]
MINE = ROOT / "docs" / "GROUP_REPORT_ABHINAV.md"
SARAH = ROOT / "docs" / "SARAH_REPORT_SECTIONS.md"
OUTPUT = ROOT / "report" / "Group53-Chicago-Report.pdf"

REPLACEMENTS = [
    ("Original download receipt absent from partner ZIP; supplied aggregates structurally verified",
     "Socrata pages retrieved 01 Dec 2026, 15:38 to 15:59 US Central (cache/chicago_raw); Spark aggregates rebuilt with the polygon filter"),
    ("The supplied incident Parquet was structurally verified for 77 communities, 36 historical year/month combinations per community and internally consistent category totals. This work did not independently rerun the original Spark download. The original incident receipt date must come from Abhinav's records.",
     "The incident Parquet (Task 1) was checked for 77 communities, 36 historical year/month combinations per community and internally consistent category totals: 2,772 rows and 751,392 incidents after the polygon filter. The incident data were downloaded on 2026-12-01 (see Task 1)."),
    ("Supplies deterministic historical data to the interface; these functions belong to Abhinav's agreed task area.",
     "Supplies deterministic historical data to the interface (Tasks 2 and 6)."),
    ("The architecture includes imported task interfaces solely to show their integration with Sarah's work.",
     "The architecture includes the Task 1, 2 and 6 interfaces to show how the whole system fits together."),
    ("Evidence: The full conversation export must include a missing-field exchange and an out-of-scope request. Mocked tests are labeled automated integration tests and are excluded from live-application evidence.",
     "Evidence: the conversation export (outputs/t5_transcripts.md) contains a missing-field exchange and an out-of-scope request. Tests with test doubles are labelled as automated tests and are not counted as live evidence."),
    ("preserving the partner's join convention", "preserving the shared join convention"),
    ("its semantic limits are discussed on page 8", "its limits are discussed in the verification section"),
]


def sarah_pages():
    text = SARAH.read_text(encoding="utf-8")
    for old, new in REPLACEMENTS:
        if text.count(old) != 1:
            raise ValueError("Expected one occurrence of: " + old[:60])
        text = text.replace(old, new)
    chunks = [c for c in text.split("<!-- PAGE -->") if c.strip()]
    keep = []
    for chunk in chunks:
        title = chunk.strip().splitlines()[0]
        if title.startswith(("# Sarah's API", "# Verification", "# Sarah's disclosure")):
            continue
        keep.append(chunk)
    return keep


def fixed_total(pages):
    return len(pages)


class GroupDoc(BaseDocTemplate):
    def __init__(self, path, body, total):
        self.body, self.total = body, total
        super().__init__(str(path), pagesize=common.letter, leftMargin=72, rightMargin=72, topMargin=72, bottomMargin=72,
                         title="SafeStay Chicago - Group 53 report", author="Abhinav Shorie and Sarah, Group 53")
        frame = Frame(72, 72, common.CONTENT_WIDTH, common.CONTENT_HEIGHT, leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0, id="body")
        self.addPageTemplates(PageTemplate(id="g", frames=frame, onPage=self.decorate))

    def decorate(self, c, doc):
        c.saveState()
        c.setStrokeColor(common.LINE); c.setLineWidth(.5)
        c.line(72, 744, 540, 744); c.line(72, 52, 540, 52)
        c.setFont(common.BOLD, 8); c.setFillColor(common.TEAL)
        c.drawString(72, 754, "SAFESTAY / CHICAGO")
        c.setFont(common.FONT, 7.5); c.setFillColor(common.MUTED)
        c.drawRightString(540, 754, "CS4371  |  GROUP 53")
        c.drawString(72, 38, "Group Project 2 report")
        label = f"Body {doc.page}/{self.body}" if doc.page <= self.body else f"AI appendix {doc.page - self.body}/{self.total - self.body}"
        c.drawRightString(540, 38, label)
        c.restoreState()


def main():
    mine = [c for c in MINE.read_text(encoding="utf-8").split("<!-- PAGE -->") if c.strip()]
    sarah = sarah_pages()
    # Order: overview, Tasks 1/2/3/6/7, responsible use (mine), Sarah body pages, verification and AI appendix.
    resp_idx = next(i for i, c in enumerate(mine) if c.strip().startswith("# Responsible use"))
    front, verification_and_appendix = mine[:resp_idx + 1], mine[resp_idx + 1:]
    sarah_body = [c for c in sarah if not c.strip().startswith(("# Runtime prompt", "# Task-specific"))]
    sarah_body = [c for c in sarah_body if not c.strip().startswith("# Runtime prompts")]
    sarah_prompts = [c for c in sarah if c not in sarah_body]
    ordered = front + sarah_body + [verification_and_appendix[0]] + sarah_prompts + [verification_and_appendix[1]]
    body = len(front) + len(sarah_body) + 1
    parsed = sbr.parse_pages("<!-- PAGE -->".join(ordered))
    stories = []
    for index, (title, flows) in enumerate(parsed, 1):
        if index > 1:
            stories.append(PageBreak())
        kicker = f"{index:02d} / PROJECT REPORT" if index <= body else f"A{index - body} / AI APPENDIX"
        stories.append(KeepInFrame(common.CONTENT_WIDTH, common.CONTENT_HEIGHT,
                                   [common.p(kicker, "kicker"), common.p(title, "title"), *flows],
                                   mode="error", hAlign="LEFT", vAlign="TOP"))
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    GroupDoc(OUTPUT, body, len(parsed)).build(stories)
    from pypdf import PdfReader
    pages = len(PdfReader(OUTPUT).pages)
    if pages != len(parsed):
        raise RuntimeError(f"A page overflowed: expected {len(parsed)} pages, got {pages}")
    info = {"built_at": datetime.now(timezone.utc).isoformat(), "pdf": "report/Group53-Chicago-Report.pdf",
            "body_pages": body, "appendix_pages": len(parsed) - body, "total_pages": pages,
            "pdf_sha256": hashlib.sha256(OUTPUT.read_bytes()).hexdigest()}
    (OUTPUT.parent / "group_report_build.json").write_text(json.dumps(info, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(info, indent=2))


if __name__ == "__main__":
    main()
