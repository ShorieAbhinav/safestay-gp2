"""Refresh and render Sarah's editable report contribution, without API calls.

Edit prose in docs/SARAH_REPORT_SECTIONS.md. Sections between BEGIN/END AUTO
markers are regenerated from actual project files; prose outside them is kept.
Use --prepare to refresh those sections without producing the final PDF.
"""

from __future__ import annotations

import argparse
import ast
import calendar
from datetime import datetime, timezone
import hashlib
import html
import json
from pathlib import Path
import re
import sys

import pandas as pd
from reportlab.platypus import BaseDocTemplate, Frame, PageTemplate, PageBreak, KeepInFrame, Paragraph, Spacer

import build_report as common

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import config

SOURCE = ROOT / "docs" / "SARAH_REPORT_SECTIONS.md"
OUTPUT = ROOT / "report" / "Sarah-Tasks-4-5-8-Report.pdf"


def markdown_table(headers, rows, widths=None):
    def cell(value):
        return str(value).replace("|", "/").replace("\n", "; ")
    lines = []
    if widths:
        lines.append("<!-- TABLE WIDTHS: " + ",".join(map(str, widths)) + " -->")
    lines += ["| " + " | ".join(map(cell, headers)) + " |", "| " + " | ".join("---" for _ in headers) + " |"]
    lines.extend("| " + " | ".join(map(cell, row)) + " |" for row in rows)
    return "\n".join(lines)


def prompts_from_source():
    values = {}
    for source, names in (("src/assistant.py", ("EXTRACTION_SYSTEM", "ANSWER_SYSTEM")),
                          ("src/config.py", ("T8_SUMMARY_SYSTEM", "T8_SUMMARY_INTRO"))):
        tree = ast.parse((ROOT / source).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name) and target.id in names:
                        values[target.id] = ast.literal_eval(node.value)
    # Include the assembled runtime prompt, including appended grounding rules.
    values["T8_SUMMARY_SYSTEM"] = config.T8_SUMMARY_SYSTEM
    values["FOCUS_NEARBY"] = config.APP_ANSWER_TASK_GUIDANCE["nearby"]
    values["FOCUS_NEIGHBOURHOODS"] = config.APP_ANSWER_TASK_GUIDANCE["neighbourhoods"]
    return values


def conversation_evidence():
    records = []
    for path in sorted(config.APP_CHAT_LOG_DIR.glob("*.json")):
        obj = common.load_json(path)
        if obj.get("scope") != "live_application":
            continue
        replies = [m for m in obj.get("messages", []) if m.get("role") == "assistant"]
        if not replies:
            continue
        def real_provider(message):
            candidates = [message.get(name) or {} for name in ("extraction_metadata", "summary_metadata", "llm_metadata")]
            return any(meta.get("provider") in config.LLM_ENDPOINTS and bool(meta.get("model")) and bool(meta.get("retrieved_at")) for meta in candidates)
        has_provider = any(real_provider(m) for m in replies)
        records.append({"id":obj.get("id", path.stem), "file":common.relative(path),
                        "last_status":replies[-1].get("status"), "has_provider_metadata":has_provider,
                        "has_follow_up":any(m.get("status") == "follow_up" for m in replies),
                        "has_decline":any(m.get("status") == "declined" for m in replies),
                        "complete":replies[-1].get("status") in ("answered", "table_only", "declined")})
    return records


def data_blocks():
    hotels = common.scenarios()
    places = common.place_scenarios()
    main = next((record for record in hotels if record["query"]["month"] == 3), hotels[0] if hotels else None)
    primary = places.get(3) or next(iter(places.values()), None)
    nearby = common.load_csv(config.T4_NEARBY_FILE)
    final_validation_path = config.OUTPUTS / "final_verification_results.json"
    validation_path = final_validation_path if final_validation_path.exists() else config.VALIDATION_FILE
    validation = common.load_json(validation_path)
    sarah_check = common.load_json(config.OUTPUTS / "sarah_check.json")
    acceptance = common.load_json(config.OUTPUTS / "t5_acceptance.json")
    conversations = conversation_evidence()
    completed_provider = sum(r["complete"] and r["has_provider_metadata"] for r in conversations)
    declines = sum(r["has_decline"] and not r["has_provider_metadata"] for r in conversations)
    follow_ups = sum(r["has_follow_up"] and r["has_provider_metadata"] for r in conversations)
    transcript_exists = config.T5_TRANSCRIPTS_FILE.exists()
    month_names = ", ".join(calendar.month_name[m] for m in sorted(places)) or "None"
    boundaries, catalogue = None, None
    if main:
        for item in main["meta"].get("sources", []):
            if "boundar" in item.get("description", "").lower(): boundaries = item.get("retrieved_at")
            if "inventory" in item.get("description", "").lower(): catalogue = item.get("retrieved_at")
    source_rows = [
        ["Chicago community boundaries", "Dataset igwz-8jzy; polygons and canonical community names", common.short_stamp(boundaries)],
        ["Xotelo catalogue", "Chicago destination g35805; paged inventory", common.short_stamp(catalogue)],
    ]
    for record in hotels:
        source_rows.append(["Xotelo " + calendar.month_name[record["query"]["month"]] + " rates", "Exact stay, adults, one room, USD", common.stamp_range(record["frame"].retrieved_at.dropna())])
    source_rows += [
        ["OpenStreetMap / Overpass", "Named attractions, parks, tags and coordinates", common.stamp_range(primary["meta"].get("sources", {}).get("attraction_retrieved_at", [])) if primary else "No output"],
        ["Imported incident aggregates", "2022-2024 reports; 77 communities", "Original download receipt absent from partner ZIP; supplied aggregates structurally verified"],
    ]
    scenario_rows = []
    for record in hotels:
        f, q = record["frame"], record["query"]
        scenario_rows.append([q["check_in"] + " to " + q["check_out"], len(f), int(f.cheapest_nightly.notna().sum()), int(f.cheapest_nightly.isna().sum()), common.money(q["max_price_per_night"])])
    hotel_rows, cheapest, outside, stay_text = [], None, None, "No hotel scenario is available."
    if main:
        f, q = main["frame"], main["query"]
        eligible = f[f.cheapest_nightly.notna() & (f.cheapest_nightly > 0) & (f.cheapest_nightly <= q["max_price_per_night"])].sort_values(["cheapest_nightly", "hotel"])
        for row in eligible.head(5).to_dict("records"):
            hotel_rows.append([row["hotel"], row["neighbourhood"], row["cheapest_site"], common.money(row["cheapest_nightly"]), common.money(row["total_stay"])])
        cheapest = eligible.iloc[0].to_dict() if not eligible.empty else None
        outside_frame = eligible[~eligible.neighbourhood.isin(q.get("excluded_top5", [])) & eligible.neighbourhood.notna()]
        outside = outside_frame.iloc[0].to_dict() if not outside_frame.empty else None
        stay_text = f"Displayed example: {q['check_in']} to {q['check_out']}; {q['nights']} nights, {q['guests']} adults, {q['rooms']} room, {q['currency']}, budget {common.money(q['max_price_per_night'])} per night."
    near_rows = []
    if not nearby.empty:
        for key, group in nearby.groupby("selected_hotel_key", sort=False):
            row = group.iloc[0]
            near_rows.append([row.selected_hotel, row.hotel, common.fmt(row.distance_km, 3), common.money(row.cheapest_nightly)])
    place_rows = []
    if primary:
        for row in primary["frame"].head(10).to_dict("records"):
            place_rows.append([int(row["rank"]), row["attraction"], row["neighbourhood"], int(row["hotels_within_1km"]), common.money(row["cheapest_nearby_nightly"])])
    area_rows, status_rows, grounding_records = [], [], {}
    for month, record in sorted(places.items())[:2]:
        area = record["areas"]
        for row in area[common.bool_series(area.eligible_for_stay)].head(5).to_dict("records"):
            area_rows.append([calendar.month_abbr[month], row["neighbourhood"], int(row["attraction_count"]), common.fmt(row["month_avg"]), int(row["hotels_within_budget"]), common.money(row["median_nightly"])])
        grounding = record["meta"].get("grounding") or {}
        grounding_records[calendar.month_name[month]] = grounding
        if grounding:
            receipt = "verified model receipt" if grounding.get("metadata_verified") else "no verified model receipt"
            numbers = ("numbers passed" if grounding.get("numbers_ok") else "numbers failed") if grounding.get("number_check_performed") else "number check not performed"
            summary_status = str(grounding.get("status", "unreported")) + "; " + receipt + "; " + numbers + "."
            if grounding.get("retrieved_at"):
                summary_status += " " + str(grounding.get("provider")) + "/" + str(grounding.get("model")) + "; " + common.short_stamp(grounding["retrieved_at"]) + "."
        else:
            summary_status = record["meta"].get("summary_status", "No recorded summary status")
        status_rows.append([calendar.month_name[month], summary_status])
    suites = validation.get("junit_suites", [])
    junit_total = sum(int(s.get("tests", 0)) for s in suites)
    junit_bad = sum(int(s.get("errors", 0)) + int(s.get("failures", 0)) for s in suites)
    integration = validation.get("app_integration", {})
    test_text = (f"The recorded validation run has {validation.get('pytest_passed', 'unreported')} tests and {validation.get('pytest_subtests_passed', 'unreported')} subtests passed; {junit_total} JUnit cases, {junit_bad} failures/errors. "
                 f"Earlier real-cache AppTest recorded map table sizes {', '.join(map(str, integration.get('map_table_row_counts', [])))} and {integration.get('api_stats', {}).get('api_calls', 'unreported')} API calls. "
                 "This is implementation verification; it does not measure Task 7 model accuracy.")
    llm_text = (f"Recorded live-application sessions: {len(conversations)}. Completed sessions containing provider metadata: {completed_provider}; deterministic scope-decline sessions: {declines}; sessions with provider metadata and a follow-up: {follow_ups}. "
                + ("The Task 5 Markdown export is present; inspect its complete turns against the logs before claiming rubric completion." if transcript_exists else "The required t5_transcripts.md export is not yet present. Five complete conversations still require actual execution."))
    if acceptance:
        scenarios = acceptance.get("scenarios", [])
        passed = sum(item.get("passed") is True for item in scenarios if isinstance(item, dict))
        llm_text += (f" The saved acceptance manifest verifies {passed}/{len(scenarios)} scenarios; overall passed={acceptance.get('passed')}; "
                     f"transcripts written={acceptance.get('transcripts_written')}. Recorded {common.short_stamp(acceptance.get('recorded_at'))}.")
    else:
        llm_text += " No acceptance manifest yet verifies successful real-model conversations."
    def check_label(value):
        return "passed" if value is True else "incomplete" if value is False else "not recorded"
    if sarah_check:
        check_text = ("Recorded Sarah-only checker: implementation checks " + check_label(sarah_check.get("implementation_checks_passed"))
                      + "; live-evidence checks " + check_label(sarah_check.get("live_evidence_checks_passed")) + ". "
                      + str(len(sarah_check.get("blockers", []))) + " blockers and " + str(len(sarah_check.get("manual_review", [])))
                      + " manual-review items are recorded. The checker does not assess completion of the whole team submission.")
    else:
        check_text = "The separate Sarah-only checker has not been recorded in this snapshot. The evidence tables below identify the implemented work and the live-evidence boundary directly."
    count = len(main["frame"]) if main else 0
    named_hotels = int(main["frame"].accommodation_type.eq("Hotel").sum()) if main and "accommodation_type" in main["frame"] else "unreported"
    attractions = len(primary["frame"]) if primary else 0
    blocks = {
        "BUILD_DATE": "Evidence assembled " + datetime.now(timezone.utc).strftime("%d %B %Y, %H:%M UTC") + ". Original source receipt times remain listed separately.",
        "SCOPE_MATRIX": markdown_table(["Task", "Sarah's deliverable", "Observed evidence"], [
            ["4", "Hotel comparison, custom geography and nearby alternatives", f"{count} retrieved properties, including {named_hotels} labelled Hotel; two dated scenarios; nearby CSV for two selected properties."],
            ["5", "Local Streamlit chat/map app, validation and grounded answers", f"Implementation and AppTest evidence available. {completed_provider} completed sessions with provider metadata; live receipts are assessed separately."],
            ["8", "Attractions, neighbourhood rankings and checked summaries", f"{attractions} named attractions; {month_names} output sets. Each summary's actual status is shown on page 7."],
        ], [40, 190, 238]),
        "SARAH_CHECK": check_text,
        "SOURCE_TABLE": markdown_table(["Source", "Use", "Recorded receipt (UTC)"], source_rows, [117,151,200]),
        "SCENARIOS": markdown_table(["Exact hotel stay", "Properties", "Quoted", "Unavailable", "Budget/night"], scenario_rows, [172,67,62,79,88]),
        "STAY_CONTEXT": stay_text,
        "HOTEL_RESULTS": markdown_table(["Hotel", "Community", "Cheapest site", "Nightly", "Total"], hotel_rows, [150,105,83,65,65]),
        "CHEAPEST_FINDINGS": (f"The cheapest returned budget-eligible quote is {cheapest['hotel']} at {common.money(cheapest['cheapest_nightly'])} per night from {cheapest['cheapest_site']}. " if cheapest else "No budget-eligible quote is present. ") + (f"Outside the chosen month's five highest-count communities, the cheapest eligible quote is {outside['hotel']} in {outside['neighbourhood']} at {common.money(outside['cheapest_nightly'])} per night." if outside else "No eligible quote outside that list is evidenced."),
        "NEARBY_RESULTS": markdown_table(["Selected hotel", "Cheapest nearby example", "Distance km", "Nightly"], near_rows, [150,170,70,78]),
        "NEARBY_COUNTS": f"The full nearby CSV retains {len(nearby)} alternatives across {nearby.selected_hotel_key.nunique() if not nearby.empty else 0} selected hotels. The compact examples above are not the complete output; all qualifying retrieved neighbours remain in t4_nearby.csv.",
        "LIVE_EVIDENCE": llm_text,
        "ATTRACTIONS": markdown_table(["Rank", "Attraction", "Community", "Hotels <1 km", "Lowest nearby quote"], place_rows, [44,166,99,60,99]),
        "ATTRACTION_COVERAGE": f"The current source yields {attractions} named, geolocated attractions after filtering and duplicate handling. Outputs for {month_names} reuse the same timestamped OSM source and each month's own dated hotel quotes. Displayed month: {calendar.month_name[int(primary['frame']['month'].iloc[0])] if primary else 'unavailable'}.",
        "AREAS": markdown_table(["Month", "Community", "Places", "Incidents avg.", "Hotels in budget", "Median nightly"], area_rows, [47,120,45,86,78,92]),
        "SUMMARY_STATUS": "\n".join("- " + month + ": " + status for month,status in status_rows),
        "VALIDATION": test_text + " " + validation.get("browser_limitation", "No separate visual browser result recorded."),
        "AI_EVIDENCE": f"Development-chat PDFs currently present: {len(list(config.AI_TRANSCRIPTS_DIR.glob('*.pdf')))}. File count does not establish transcript completeness or Sarah's personal review. The complete original development conversation must be included in the final group's ai_transcripts folder.",
    }
    for name, value in prompts_from_source().items():
        blocks[name] = "```text\n" + value + "\n```"
    metadata = {"hotel_scenarios":scenario_rows,"task8_months":sorted(places),"attraction_count":attractions,
                "conversation_evidence":conversations,"task5_export_present":transcript_exists,
                "completed_provider_sessions":completed_provider,"deterministic_decline_sessions":declines,
                "provider_followup_sessions":follow_ups,"summary_status":status_rows,
                "task8_grounding":grounding_records,
                "sarah_check":sarah_check,"task5_acceptance":acceptance,
                "validation_source":common.relative(validation_path)}
    return blocks, metadata


def refresh_source(path):
    text = path.read_text(encoding="utf-8")
    blocks, metadata = data_blocks()
    for name, value in blocks.items():
        pattern = r"(<!-- BEGIN AUTO:" + re.escape(name) + r" -->).*?(<!-- END AUTO:" + re.escape(name) + r" -->)"
        text, count = re.subn(pattern, lambda m: m.group(1) + "\n" + value + "\n" + m.group(2), text, flags=re.S)
        if count != 1:
            raise ValueError(f"Expected exactly one source block for {name}; found {count}.")
    path.write_text(text, encoding="utf-8")
    return text, metadata


def inline(text):
    escaped = html.escape(common.clean(text))
    escaped = re.sub(r"`([^`]+)`", r'<font name="' + common.MONO + r'">\1</font>', escaped)
    escaped = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", escaped)
    return escaped


def paragraph(text, kind="body"):
    return Paragraph(inline(text), common.STYLES[kind])


def parse_pages(text):
    pages = []
    for chunk in text.split("<!-- PAGE -->"):
        if not chunk.strip(): continue
        lines = chunk.strip().splitlines()
        if not lines[0].startswith("# "):
            raise ValueError("Each page must begin with a level-one heading.")
        title, body, widths, index = lines[0][2:], [], None, 1
        while index < len(lines):
            line = lines[index].strip()
            if not line:
                index += 1; continue
            match = re.match(r"<!-- TABLE WIDTHS: (.*?) -->", line)
            if match:
                widths = [float(n) for n in match.group(1).split(",")]
                if abs(sum(widths) - common.CONTENT_WIDTH) > .01: raise ValueError("Table widths must total 468 points.")
                index += 1; continue
            if line == "<!-- ARCHITECTURE -->":
                body += [common.Architecture(), Spacer(1,8)]; index += 1; continue
            if line.startswith("<!--"):
                index += 1; continue
            if line.startswith("## "):
                body.append(common.heading(line[3:])); index += 1; continue
            if line.startswith("```"):
                block=[]; index += 1
                while index < len(lines) and not lines[index].strip().startswith("```"):
                    block.append(lines[index]); index += 1
                body.append(common.p("\n".join(block),"mono")); index += 1; continue
            if line.startswith("|"):
                rows=[]
                while index < len(lines) and lines[index].strip().startswith("|"):
                    cells=[v.strip() for v in lines[index].strip().strip("|").split("|")]
                    if not all(re.fullmatch(r":?-+:?", v.replace(" ","")) for v in cells): rows.append(cells)
                    index += 1
                body += [common.table(rows[0],rows[1:],widths,small=True),Spacer(1,8)]
                widths=None; continue
            if line.startswith("- "):
                body.append(paragraph("• " + line[2:],"small")); index += 1; continue
            paragraph_lines=[line]; index += 1
            while index < len(lines) and lines[index].strip() and not lines[index].strip().startswith(("#", "<!--", "|", "```", "- ")):
                paragraph_lines.append(lines[index].strip()); index += 1
            text=" ".join(paragraph_lines)
            kind="caption" if text.startswith("Sources:") else "small" if text.startswith("Evidence:") else "body"
            body.append(paragraph(text,kind))
        pages.append((title,body))
    return pages


class SarahDoc(BaseDocTemplate):
    def __init__(self,path,total):
        self.total=total
        super().__init__(str(path),pagesize=common.letter,leftMargin=72,rightMargin=72,topMargin=72,bottomMargin=72,
                         title="SafeStay: Sarah's Tasks 4, 5 and 8 report contribution",author="Sarah / Group 53")
        frame=Frame(72,72,common.CONTENT_WIDTH,common.CONTENT_HEIGHT,leftPadding=0,rightPadding=0,topPadding=0,bottomPadding=0,id="body")
        self.addPageTemplates(PageTemplate(id="Sarah",frames=frame,onPage=self.decorate))

    def decorate(self,canvas,doc):
        canvas.saveState()
        canvas.setStrokeColor(common.LINE); canvas.setLineWidth(.5)
        canvas.line(72,744,540,744); canvas.line(72,52,540,52)
        canvas.setFont(common.BOLD,8); canvas.setFillColor(common.TEAL)
        canvas.drawString(72,754,"SAFESTAY / SARAH'S CONTRIBUTION")
        canvas.setFont(common.FONT,7.5); canvas.setFillColor(common.MUTED)
        canvas.drawRightString(540,754,"GROUP 53 / CHICAGO")
        canvas.drawString(72,38,"TASKS 4, 5 AND 8 / FOR INTEGRATION INTO THE TEAM REPORT")
        canvas.drawRightString(540,38,f"{doc.page}/{self.total}")
        canvas.restoreState()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source",type=Path,default=SOURCE)
    parser.add_argument("--output",type=Path,default=OUTPUT)
    parser.add_argument("--prepare",action="store_true",help="Refresh editable data blocks, without rendering the PDF.")
    parser.add_argument("--no-refresh",action="store_true",help="Render the Markdown exactly as edited, without replacing data blocks.")
    args=parser.parse_args()
    if args.no_refresh:
        text=args.source.read_text(encoding="utf-8"); metadata={"data_blocks_refreshed":False}
    else:
        text,metadata=refresh_source(args.source)
    metadata.update({"built_at":datetime.now(timezone.utc).isoformat(),"source":common.relative(args.source),
                     "scope":"Sarah's Tasks 4/5/8 contribution; not the final complete group report.",
                     "source_sha256":hashlib.sha256(args.source.read_bytes()).hexdigest(),"prepared_only":args.prepare})
    if not args.prepare:
        pages=parse_pages(text); stories=[]
        for index,(title,body) in enumerate(pages,1):
            if index>1: stories.append(PageBreak())
            flows=[common.p(f"{index:02d} / SARAH'S REPORT SECTIONS","kicker"),common.p(title,"title"),*body]
            stories.append(KeepInFrame(common.CONTENT_WIDTH,common.CONTENT_HEIGHT,flows,mode="error",hAlign="LEFT",vAlign="TOP"))
        args.output.parent.mkdir(parents=True,exist_ok=True)
        SarahDoc(args.output,len(pages)).build(stories)
        from pypdf import PdfReader
        actual=len(PdfReader(args.output).pages)
        if actual != len(pages): raise RuntimeError("Unexpected generated page count.")
        metadata.update({"pdf":common.relative(args.output),"total_pages":actual,
                         "pdf_sha256":hashlib.sha256(args.output.read_bytes()).hexdigest()})
    manifest=args.output.parent/"sarah_report_build.json"
    manifest.parent.mkdir(parents=True,exist_ok=True)
    manifest.write_text(json.dumps(metadata,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(metadata,indent=2))


if __name__=="__main__":
    main()
