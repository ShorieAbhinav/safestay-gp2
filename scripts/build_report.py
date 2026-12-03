"""Build a source-driven, explicitly incomplete SafeStay report draft.

Run from the repository root: python scripts/build_report.py
No API calls occur. Sources and output metadata are read from the current files.
The DRAFT label is intentional and is never automatically removed by this script.
"""

from __future__ import annotations

import argparse
import ast
import calendar
from datetime import datetime, timezone
import html
import json
import math
from pathlib import Path
import re
import sys

import pandas as pd
import reportlab
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT, TA_CENTER
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    BaseDocTemplate, Frame, PageTemplate, Paragraph, Spacer, Table, TableStyle,
    PageBreak, KeepInFrame, Flowable,
)

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import config

NAVY = colors.HexColor("#142B46")
TEAL = colors.HexColor("#197E86")
INK = colors.HexColor("#243546")
MUTED = colors.HexColor("#586A7C")
PALE = colors.HexColor("#EDF5F6")
LINE = colors.HexColor("#DAE3EA")
AMBER = colors.HexColor("#9B4F12")
AMBER_PALE = colors.HexColor("#FFF3E5")
WHITE = colors.white
WIDTH, HEIGHT = letter
MARGIN = 72
CONTENT_WIDTH = WIDTH - MARGIN * 2
CONTENT_HEIGHT = HEIGHT - MARGIN * 2
BODY_PAGES = 14
TOTAL_PAGES = 16


def register_fonts():
    folder = Path("/usr/share/fonts/truetype/dejavu")
    regular, bold, mono = folder / "DejaVuSans.ttf", folder / "DejaVuSans-Bold.ttf", folder / "DejaVuSansMono.ttf"
    if not regular.exists():
        folder = Path(reportlab.__file__).parent / "fonts"
        regular, bold, mono = folder / "Vera.ttf", folder / "VeraBd.ttf", folder / "VeraMono.ttf"
    if regular.exists() and bold.exists():
        pdfmetrics.registerFont(TTFont("Report", str(regular)))
        pdfmetrics.registerFont(TTFont("ReportBold", str(bold)))
        pdfmetrics.registerFont(TTFont("ReportMono", str(mono if mono.exists() else regular)))
        pdfmetrics.registerFontFamily("Report", normal="Report", bold="ReportBold", italic="Report", boldItalic="ReportBold")
    else:
        pdfmetrics.registerFontFamily("Helvetica", normal="Helvetica", bold="Helvetica-Bold", italic="Helvetica-Oblique", boldItalic="Helvetica-BoldOblique")
        return "Helvetica", "Helvetica-Bold", "Courier"
    return "Report", "ReportBold", "ReportMono"


FONT, BOLD, MONO = register_fonts()
STYLES = {
    "body": ParagraphStyle("body", fontName=FONT, fontSize=9.6, leading=13.4, textColor=INK, spaceAfter=7),
    "small": ParagraphStyle("small", fontName=FONT, fontSize=8.4, leading=11.3, textColor=MUTED, spaceAfter=6),
    "caption": ParagraphStyle("caption", fontName=FONT, fontSize=7.6, leading=10.2, textColor=MUTED, spaceAfter=6),
    "title": ParagraphStyle("title", fontName=BOLD, fontSize=22, leading=27, textColor=NAVY, spaceAfter=13),
    "kicker": ParagraphStyle("kicker", fontName=BOLD, fontSize=8.3, leading=11, textColor=TEAL, spaceAfter=6),
    "sub": ParagraphStyle("sub", fontName=BOLD, fontSize=11.5, leading=15, textColor=NAVY, spaceBefore=5, spaceAfter=6),
    "table": ParagraphStyle("table", fontName=FONT, fontSize=8.3, leading=11.1, textColor=INK),
    "th": ParagraphStyle("th", fontName=BOLD, fontSize=8.2, leading=11.1, textColor=WHITE),
    "mono": ParagraphStyle("mono", fontName=MONO, fontSize=8.4, leading=11.8, textColor=INK, spaceAfter=8),
    "cover": ParagraphStyle("cover", fontName=BOLD, fontSize=42, leading=46, textColor=NAVY, spaceAfter=8),
    "subtitle": ParagraphStyle("subtitle", fontName=FONT, fontSize=17, leading=22, textColor=TEAL, spaceAfter=16),
}


def clean(text):
    return str(text).replace("\u2011", "-").replace("\u2013", "-").replace("\u2014", "-").replace("’", "'").replace("“", '"').replace("”", '"')


def p(text, kind="body", raw=False):
    value = clean(text)
    return Paragraph(value if raw else html.escape(value).replace("\n", "<br/>"), STYLES[kind])


def heading(text):
    return p(text, "sub")


def table(headers, rows, widths=None, *, small=False):
    data = [[p(value, "th") for value in headers]]
    data += [[p(value, "caption" if small else "table") for value in row] for row in rows]
    widths = widths or [CONTENT_WIDTH / len(headers)] * len(headers)
    t = Table(data, colWidths=widths, repeatRows=1, hAlign="LEFT")
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 7),
        ("RIGHTPADDING", (0, 0), (-1, -1), 7),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [WHITE, colors.HexColor("#F4F7FA")]),
        ("LINEBELOW", (0, 0), (-1, 0), 0.6, NAVY),
        ("LINEBELOW", (0, 1), (-1, -1), 0.35, LINE),
    ]))
    return t


def callout(title, text, warning=False):
    t = Table([[p(title, "sub")], [p(text, "small")]], colWidths=[CONTENT_WIDTH])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), AMBER_PALE if warning else PALE),
        ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#E3B582") if warning else colors.HexColor("#BFD7D9")),
        ("LEFTPADDING", (0, 0), (-1, -1), 11), ("RIGHTPADDING", (0, 0), (-1, -1), 11),
        ("TOPPADDING", (0, 0), (-1, 0), 6), ("BOTTOMPADDING", (0, 1), (-1, 1), 7),
    ]))
    return t


def fmt(value, decimals=1, missing="Unavailable"):
    try:
        number = float(value)
        if not math.isfinite(number):
            return missing
        return f"{number:,.{decimals}f}"
    except (ValueError, TypeError):
        return missing


def money(value):
    result = fmt(value, 2)
    return result if result == "Unavailable" else "$" + result


def load_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def load_csv(path):
    try:
        return pd.read_csv(path)
    except (OSError, ValueError):
        return pd.DataFrame()


def relative(path):
    try:
        return str(Path(path).relative_to(ROOT)).replace("\\", "/")
    except ValueError:
        return str(path)


def short_stamp(value):
    if not value or str(value) in ("nan", "None"):
        return "Not recorded"
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            return str(value) + " (timezone unspecified)"
        return dt.astimezone(timezone.utc).strftime("%d %b %Y %H:%M:%S UTC")
    except ValueError:
        return str(value)


def stamp_range(values):
    stamps = sorted({str(v) for v in values if v and str(v) not in ("nan", "None")})
    if not stamps:
        return "Not recorded"
    if len(stamps) == 1:
        return short_stamp(stamps[0])
    return short_stamp(stamps[0]) + "\nto " + short_stamp(stamps[-1])


def scenarios():
    records = []
    seen = set()
    for path in [config.T4_HOTELS_FILE, *sorted(config.SCENARIO_DIR.glob("*/t4_hotels.csv"))]:
        frame = load_csv(path)
        meta = load_json(path.parent / config.T4_PROVENANCE_NAME)
        query = meta.get("query", {})
        if frame.empty or not query:
            continue
        key = (query.get("check_in"), query.get("check_out"), query.get("guests"))
        if key not in seen:
            seen.add(key)
            records.append({"path":path, "frame":frame, "meta":meta, "query":query})
    return records


def place_scenarios():
    result = {}
    for path in sorted(config.OUTPUTS.glob("t8_attractions_*.csv")):
        frame = load_csv(path)
        if frame.empty or "month" not in frame:
            continue
        month = int(frame["month"].iloc[0])
        name = calendar.month_name[month].lower()
        result[month] = {"path":path, "frame":frame,
                         "areas":load_csv(config.OUTPUTS / config.T8_NEIGHBOURHOODS_PATTERN.format(month=name)),
                         "meta":load_json(config.OUTPUTS / config.T8_PROVENANCE_PATTERN.format(month=name))}
    return result


def bool_series(series):
    return series.astype(str).str.lower().eq("true")


def task2_intro_template():
    tree = ast.parse((ROOT / "src/t2_run.py").read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and any(isinstance(target, ast.Name) and target.id == "intro" for target in node.targets):
            if isinstance(node.value, ast.JoinedStr):
                return "".join(value.value if isinstance(value, ast.Constant) else "{" + ast.unparse(value.value) + "}" for value in node.value.values)
    raise ValueError("The Task 2 user introduction could not be extracted from source.")


def prompt_catalog():
    entries = []
    candidates = [("src/assistant.py", ("EXTRACTION_SYSTEM", "ANSWER_SYSTEM")),
                  ("src/config.py", ("T8_SUMMARY_SYSTEM", "T8_SUMMARY_INTRO")),
                  ("src/t2_run.py", ("SYSTEM",)),
                  ("src/refresh_summaries.py", ("SYSTEM", "TASK8_SYSTEM", "PLACES_SYSTEM"))]
    for source, names in candidates:
        path = ROOT / source
        if not path.exists():
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign) and any(isinstance(target, ast.Name) and target.id in names for target in node.targets):
                try:
                    value = ast.literal_eval(node.value)
                except (ValueError, TypeError):
                    continue
                if isinstance(value, str):
                    name = next(target.id for target in node.targets if isinstance(target, ast.Name) and target.id in names)
                    entries.append((source, name, value))
    lines = ["# Exact runtime prompt catalog", "", "Generated from the current source by scripts/build_report.py; these are runtime prompts, separate from development AI chats.", ""]
    for source, name, value in entries:
        lines.extend([f"## {source}: {name}", "", "```text", value, "```", ""])
    lines.extend(["## src/t2_run.py: full user-introduction template", "", "The {name} placeholder is the selected calendar month; it is followed by the verified fifteen-row CSV through grounded_summary.", "", "```text", task2_intro_template(), "```", ""])
    lines.extend(["## User-message templates and runtime payloads", "",
                  "- src/assistant.py: extract_request sends today's date, the application city, prior validated fields, and the new message as JSON.",
                  '- src/assistant.py: the grounded-answer user introduction is exactly: "Answer the traveler from these results."',
                  '- app.py: the monthly-outlook user introduction is exactly: "Explain the monthly outlook from these rows."',
                  "- src/grounded.py: grounded_summary sends user_intro plus VERIFIED DATA (CSV or JSON), then appends unmatched numbers when retrying.",
                  "- src/t2_run.py: intro describes the selected month, three-year month_avg, city share and seasonal_ratio, followed by the fifteen rows.",
                  "- src/places.py: summary_data serializes the selected month, budget, exact hotel query, top ten attractions and top five eligible neighbourhoods.",
                  "- src/places.py: the command-line runner uses config.T8_SUMMARY_SYSTEM and config.T8_SUMMARY_INTRO; --table-only deliberately skips a model request and --offline forwards cache-only behavior to grounded_summary.",
                  "- src/refresh_summaries.py calls places.generate_task8_summary, which uses config.T8_SUMMARY_SYSTEM and config.T8_SUMMARY_INTRO and retains the model receipt for verification.",
                  "- Task 3 and Task 7 prompts/results must be added from Abhinav's actual completed work; no absent prompt is reconstructed as if executed.", ""])
    destination = ROOT / "docs" / "PROMPT_CATALOG.md"
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text("\n".join(lines), encoding="utf-8")
    return entries


class Architecture(Flowable):
    def __init__(self):
        super().__init__()
        self.width, self.height = CONTENT_WIDTH, 240

    def draw(self):
        c = self.canv
        def box(x, y, w, h, title, subtitle="", fill=PALE):
            c.setFillColor(fill); c.setStrokeColor(LINE)
            c.roundRect(x,y,w,h,6,fill=1,stroke=1)
            c.setFillColor(NAVY); c.setFont(BOLD,8.5)
            c.drawCentredString(x+w/2,y+h-16,title)
            if subtitle:
                c.setFont(FONT,7.1);c.setFillColor(MUTED)
                c.drawCentredString(x+w/2,y+10,subtitle)
        def arrow(x1,y1,x2,y2):
            c.setStrokeColor(TEAL);c.setFillColor(TEAL);c.setLineWidth(1)
            c.line(x1,y1,x2,y2)
            if abs(x2-x1) < abs(y2-y1):
                direction = 1 if y2>y1 else -1
                path=c.beginPath();path.moveTo(x2,y2);path.lineTo(x2-3,y2-direction*5);path.lineTo(x2+3,y2-direction*5);path.close()
            else:
                direction=1 if x2>x1 else -1
                path=c.beginPath();path.moveTo(x2,y2);path.lineTo(x2-direction*5,y2-3);path.lineTo(x2-direction*5,y2+3);path.close()
            c.drawPath(path,fill=1,stroke=0)
        box(0,185,142,45,"Local Streamlit","session + collected fields")
        box(163,185,142,45,"Groq extraction","seven-field JSON")
        box(326,185,142,45,"Python validation","clarify / decline / proceed")
        arrow(142,207,163,207);arrow(305,207,326,207)
        box(0,97,142,57,"Processed local data","incidents + temperatures")
        box(163,97,142,57,"Task functions","outlook / hotels / places")
        box(326,97,142,57,"Shared API cache","Xotelo / OSM / boundaries")
        arrow(397,185,397,167);arrow(397,167,234,167);arrow(234,167,234,154)
        arrow(142,125,163,125);arrow(326,125,305,125)
        box(0,10,142,49,"Visible source tables","facts retained on failure")
        box(163,10,142,49,"Grounded Groq answer","verified CSV / JSON only")
        box(326,10,142,49,"Numerical check","pass or table-only result")
        arrow(234,97,234,59);arrow(305,34,326,34)
        arrow(397,10,397,2);arrow(397,2,71,2);arrow(71,2,71,10)
        arrow(163,34,142,34)


class ReportDoc(BaseDocTemplate):
    def __init__(self, path, built_at):
        super().__init__(str(path), pagesize=letter, leftMargin=MARGIN,rightMargin=MARGIN,topMargin=MARGIN,bottomMargin=MARGIN,
                         title="SafeStay Chicago - Report Draft", author="Group 53 - draft prepared with disclosed ChatGPT assistance")
        self.built_at=built_at
        frame=Frame(MARGIN,MARGIN,CONTENT_WIDTH,CONTENT_HEIGHT,id="body",leftPadding=0,rightPadding=0,topPadding=0,bottomPadding=0)
        self.addPageTemplates(PageTemplate(id="report",frames=[frame],onPage=self.decorate))
    def decorate(self,c,doc):
        c.saveState()
        c.setStrokeColor(LINE);c.setLineWidth(.6);c.line(MARGIN,HEIGHT-48,WIDTH-MARGIN,HEIGHT-48)
        c.setFillColor(TEAL);c.setFont(BOLD,8);c.drawString(MARGIN,HEIGHT-38,"SAFESTAY / CHICAGO")
        c.setFillColor(MUTED);c.setFont(FONT,7.5);c.drawRightString(WIDTH-MARGIN,HEIGHT-38,"CS4371  |  GROUP 53")
        c.line(MARGIN,52,WIDTH-MARGIN,52)
        c.setFillColor(AMBER);c.setFont(BOLD,7.3);c.drawString(MARGIN,38,"DRAFT - LIVE LLM / TEAM EVIDENCE PENDING")
        c.setFillColor(MUTED);c.setFont(FONT,7.3)
        label=f"Body {doc.page}/{BODY_PAGES}" if doc.page<=BODY_PAGES else f"AI appendix {doc.page-BODY_PAGES}/{TOTAL_PAGES-BODY_PAGES}"
        c.drawRightString(WIDTH-MARGIN,38,label)
        c.restoreState()


def source_line(text):
    return p("Source: " + text,"caption")


def build(destination):
    built_at=datetime.now(timezone.utc)
    stamp=built_at.strftime("%d %B %Y, %H:%M UTC")
    incident=pd.read_parquet(config.NEIGHBOURHOOD_MONTH)
    verification=load_json(config.DATA_VERIFICATION_OUTPUT)
    cleaning=load_json(config.CLEAN_LOG)
    temps=load_csv(config.T6_OUTPUT)
    hotels=scenarios()
    places=place_scenarios()
    main=hotels[0] if hotels else None
    primary_places=places.get(3) or next(iter(places.values()),None)
    july_places=places.get(7)
    validation=load_json(config.VALIDATION_FILE)
    prompts=prompt_catalog()
    stories=[]

    def page(number,title,body,kicker=None):
        if stories:
            stories.append(PageBreak())
        flows=[p(kicker or f"{number:02d} / PROJECT REPORT","kicker"),p(title,"title"),*body]
        stories.append(KeepInFrame(CONTENT_WIDTH,CONTENT_HEIGHT,flows,mode="error",hAlign="LEFT",vAlign="TOP"))

    total=int(incident.total.sum())
    hotel_count=len(main["frame"]) if main else 0
    priced=int(main["frame"].cheapest_nightly.notna().sum()) if main else 0
    attraction_count=len(primary_places["frame"]) if primary_places else 0
    # 1. Cover / decision-ready status.
    page(1,"",[
        p("SafeStay","cover"),p("Chicago trip planning\nwith traceable source data","subtitle"),
        p("CS4371 Foundations of Big Data Management and Analytics\nFall 2026 - Group Project 2\nContributors: Sarah and Abhinav","body"),
        p("Draft built " + stamp + ". Deadline: December 5, 2026, 11:59 pm (America/Chicago).","small"),
        callout("Draft status", "This is a formatted evidence-based working report, not a final submission. Real Groq conversations, the two-provider Task 3 comparison, the hand-labelled Task 7 evaluation, complete development-AI chat PDFs and team review remain pending unless explicitly evidenced in the current outputs.",True),
        Spacer(1,13),
        table(["Historical foundation","Hotel evidence","Place evidence"],[[f"{total:,} reported incidents\n77 community areas\n2022-2024",f"{hotel_count} retrieved accommodations\n{priced} with usable quotes\nDated Xotelo responses",f"{attraction_count} named OSM places\nMapped to communities\nTimestamped source cache"]]),
        Spacer(1,10),heading("What the system does"),
        p("A local Streamlit app combines monthly reported-incident patterns, hotel price comparisons, attraction context and historical temperature preferences. Language models interpret requests and draft constrained explanations; Python computes the values and checks generated numbers before display."),
        p("The available data supports a real deterministic demonstration. It does not yet establish successful live model extraction or measured model accuracy. This distinction is retained throughout the report."),
        source_line("outputs/neighbourhood_month.parquet; t4_hotels.csv; t8_attractions_<month>.csv; source-response cache. Imported Task 1 results were structurally verified, not independently rerun."),
    ],kicker="WORKING REPORT / VERIFIED DATA + EXPLICIT GAPS")

    # 2. Architecture.
    page(2,"Architecture and interfaces",[
        p("The application keeps source retrieval, calculation and language generation as distinct steps. Only validated requests reach the task functions, and generated explanations are never used as the source of a hotel price or incident count."),
        Architecture(),Spacer(1,8),
        table(["Contract","Role"],[
            ["cached_json(key_parts, fetch)","Returns (data, retrieved_at, from_cache); richer internal metadata preserves age and failure status."],
            ["find_neighbourhood(lon, lat, features)","Returns the canonical uppercase Chicago community name or None."],
            ["find_hotels(check_in, nights, guests, max_price, month)","Returns the agreed hotel DataFrame, all per-site offers and quote provenance."],
            ["outlook(month) / best_months()","Use small processed tables; no model-generated numerical input."],
        ],[188,280]),Spacer(1,8),
        p("Uppercase community names join hotel and attraction coordinates to Abhinav's incident aggregates. Months are integers, temperatures use degrees Fahrenheit and distances use kilometres. The code preserves these conventions rather than substituting community IDs in one module."),
        source_line("CONVENTIONS.md; src/assistant.py; src/facts.py; src/cache.py; src/geo.py; app.py."),
    ])

    # 3. Provenance.
    boundaries_stamp=None; catalogue_stamp=None
    if main:
        for s in main["meta"].get("sources",[]):
            if "boundar" in s.get("description","").lower(): boundaries_stamp=s.get("retrieved_at")
            if "inventory" in s.get("description","").lower(): catalogue_stamp=s.get("retrieved_at")
    attraction_stamps=primary_places["meta"].get("sources",{}).get("attraction_retrieved_at",[]) if primary_places else []
    rows=[
        ["Chicago police incidents\nijzp-q8t2","2022-2024 reports; imported Spark aggregates","Original receipt time absent from supplied ZIP"],
        ["Community boundaries\nigwz-8jzy","GeoJSON polygons and canonical names",short_stamp(boundaries_stamp)],
        ["Xotelo catalogue\ng35805","Chicago destination, paged inventory",short_stamp(catalogue_stamp)],
        *[["Xotelo dated rates\n" + calendar.month_name[int(record["query"]["month"])] + " stay", "Exact dates, adults, one room, USD", stamp_range(record["frame"].retrieved_at.dropna())] for record in hotels],
        ["OpenStreetMap / Overpass","Named attractions, parks and tags",stamp_range(attraction_stamps)],
        ["Course temperature CSV","Chicago daily observations, 2020-2024","Course-supplied file; no weather API called"],
        ["Groq main model","Extraction and grounded explanation","No successful live run evidenced in this draft"],
    ]
    page(3,"Data sources and retrieval dates",[
        table(["Source","Purpose","Recorded retrieval (UTC)"],rows,[137,157,174],small=True),Spacer(1,10),
        p("Every hotel row retains its own exact receipt timestamp. The ranges above summarize those records; they do not replace per-quote provenance. A repeated display is marked cached and its age is calculated from the original receipt time."),
        p("The supplied incident table contains 2,772 neighbourhood/year/month rows, and the course file contains 1,827 Chicago daily temperatures. Source-file SHA-256 hashes and verification scope are recorded in outputs/data_verification.json. Do not use the ZIP upload date as the original police-data retrieval date."),
        heading("Primary documentation"),
        p("Xotelo: https://xotelo.com/\nChicago data: https://data.cityofchicago.org/\nOSM attribution/licence: https://www.openstreetmap.org/copyright\nGroq API: https://console.groq.com/docs/openai\nStreamlit map: https://docs.streamlit.io/develop/api-reference/charts/st.map","small"),
        source_line("outputs/t4_provenance.json; t8_provenance_<month>.json; per-row retrieved_at; data_verification.json. See also assignment Appendix A."),
    ])

    # 4. Incident foundation and outlook.
    cleaning_rows=[];prev=None
    for label,n in cleaning if isinstance(cleaning,list) else []:
        cleaning_rows.append([str(label).replace("after dropping ","After removing "),f"{n:,}","-" if prev is None else f"{prev-n:,}"]);prev=n
    july=load_csv(config.OUTPUTS/"t2_outlook_july.csv")
    december=load_csv(config.OUTPUTS/"t2_outlook_december.csv")
    outlook_rows=[]
    for name,frame in (("July",july),("December",december)):
        if not frame.empty:
            most=frame[frame["list"]=="most_incidents"].head(3)
            for row in most.to_dict("records"):
                outlook_rows.append([name,row["neighbourhood"],fmt(row["month_avg"]),fmt(row["share_pct"])+"%",fmt(row["seasonal_ratio"],2)])
    page(4,"Incident pipeline and monthly outlook",[
        p("Abhinav's supplied Spark pipeline downloaded 2022-2024 reports, removed duplicates and invalid fields, mapped offence types into persons/property/other, and built zero-complete monthly aggregates. The table totals agree with the supplied cleaning log; this development session did not redownload the full incident dataset."),
        table(["Recorded cleaning stage","Rows remaining","Removed"],cleaning_rows,[292,88,88],small=True),Spacer(1,8),
        p("Classification maps HOMICIDE, ASSAULT, BATTERY, ROBBERY, sexual offences, KIDNAPPING, HUMAN TRAFFICKING, INTIMIDATION, STALKING and child-involving offences to persons. THEFT, BURGLARY, MOTOR VEHICLE THEFT, CRIMINAL DAMAGE, ARSON, CRIMINAL TRESPASS and DECEPTIVE PRACTICE map to property. Remaining types map to other. Exact spellings are in src/categories.py.","small"),
        table(["Month","Leading community","Month avg.","City share","Seasonal ratio"],outlook_rows,[57,160,78,80,93],small=True),Spacer(1,7),
        p("Task 2 averages each calendar month across three years, divides by the city total for share, and divides by the area's all-month average for the seasonal ratio. It separately lists highest counts, largest seasonal increases and fewest counts. The table above shows three leading count rows per supplied month; full fifteen-row outputs are included.","small"),
        p("Boundary limitation: the supplied Task 1 cleaner used a broad bounding box, not exact city-polygon inclusion. Review and rerun that stage if required before claiming polygon-verified incident counts.","small"),
        source_line("t1_summary.txt; t1_cleaning_log.json; src/categories.py; t2_outlook_july.csv; t2_outlook_december.csv; src/outlook.py."),
    ])

    # 5. Hotel quotes.
    hotel_rows=[];outside=None;cheapest=None;q={}
    if main:
        frame=main["frame"].sort_values("cheapest_nightly",na_position="last");q=main["query"]
        valid=frame[frame.cheapest_nightly.notna() & (frame.cheapest_nightly<=q["max_price_per_night"])]
        if not valid.empty: cheapest=valid.iloc[0]
        outside_frame=valid[~valid.neighbourhood.isin(q.get("excluded_top5",[]))]
        if not outside_frame.empty:outside=outside_frame.iloc[0]
        for row in frame.head(5).to_dict("records"):
            hotel_rows.append([row["hotel"],row["neighbourhood"],row["cheapest_site"],money(row["cheapest_nightly"]),money(row["total_stay"])])
    stay=f"{q.get('check_in','Pending')} to {q.get('check_out','Pending')} | {q.get('guests','?')} adults | one room | budget {money(q.get('max_price_per_night'))}/night"
    page(5,"Task 4 - dated hotel comparisons",[
        p(stay,"small"),
        p("Catalogue pagination retains named accommodations with valid coordinates inside Chicago community polygons. Each rate request includes exact dates, adults, room count and USD currency. The normal task run targets at least fifty properties; this snapshot contains " + str(hotel_count) + " properties and " + str(priced) + " usable priced records."),
        table(["Hotel","Community","Cheapest site","Nightly","Stay total"],hotel_rows,[164,102,78,62,62],small=True),Spacer(1,9),
        p("The cheapest budget-eligible option is " + (f"{cheapest['hotel']} at {money(cheapest['cheapest_nightly'])} per night, quoted by {cheapest['cheapest_site']}." if cheapest is not None else "not available in the current output.")),
        p("The cheapest eligible option outside the chosen month's five highest-count community areas is " + (f"{outside['hotel']} in {outside['neighbourhood']} at {money(outside['cheapest_nightly'])} per night." if outside is not None else "not available in the current output.")),
        callout("Price interpretation", "Each total is nightly quote multiplied by nights and rooms. The API leaves tax information unspecified for these offers; null tax is not proof of zero tax. Prices can change. 'Cheapest' means among the retrieved usable quotes, not every property in Chicago."),
        Spacer(1,9),p("All returned booking-site offers remain in prices_by_site and individual site columns. Unavailable prices stay missing and cannot win a minimum-price comparison. Service failure can use an exact-request cached response, labelled with the original receipt time and age."),
        source_line("outputs/t4_hotels.csv and t4_provenance.json. Rate receipts: " + (stamp_range(main["frame"].retrieved_at.dropna()) if main else "Pending") + ". Xotelo documentation: https://xotelo.com/"),
    ])

    # 6. Geometry, nearbys and caching.
    nearby=load_csv(config.T4_NEARBY_FILE)
    nearrows=[]
    if not nearby.empty:
        for key,group in nearby.groupby("selected_hotel_key",sort=False):
            for row in group.head(2).to_dict("records"):
                nearrows.append([row["selected_hotel"],row["hotel"],fmt(row["distance_km"],3),money(row["cheapest_nightly"])])
    page(6,"Geometry, nearby hotels and caching",[
        heading("Custom geometry"),
        p("Ray casting counts horizontal boundary crossings. An odd count means the point lies inside the exterior polygon; interior holes are excluded. Polygon and MultiPolygon inputs are supported. Exterior edges count as inside, hole edges as outside, and shared community edges use alphabetical name order for reproducibility. GeoJSON coordinates are longitude, latitude."),
        p("The custom haversine function calculates great-circle distance with mean Earth radius 6,371.0088 km. It uses radians and clamps floating-point values before inverse trigonometry. These distances are not road routes or walking times."),
        table(["Selected hotel","Example nearby alternative","Distance km","Nightly"],nearrows,[148,186,67,67],small=True),Spacer(1,7),
        p(f"The full nearby CSV has {len(nearby)} rows across " + (str(nearby.selected_hotel_key.nunique()) if not nearby.empty else "0") + " selected hotels. It retains every other retrieved property within 2 km, excludes the reference itself, and orders available quotes cheapest first. The table above is a compact example, not the complete alternative list.","small"),
        heading("Cache behavior and service failure"),
        p("Request identity includes every value that changes the response. A disk cache stores JSON and original UTC receipt time. Atomic file writes prevent partial records; process-safe service locks enforce at least one second between calls to the same service. A failed refresh preserves the last valid exact-request response and records a safe warning and current age."),
        p("HTTP error responses are retained as evidence without becoming successful cached prices. Credentials are read from environment variables and are removed from stored request metadata. Offline mode never substitutes a different stay's quote. The generic tuple interface keeps compatibility with Abhinav's LLM module."),
        source_line("src/geo.py; src/cache.py; src/hotels.py; outputs/t4_nearby.csv; tests/test_cache_geo.py and tests/test_hotels.py."),
    ])

    # 7. Places.
    place_rows=[]
    if primary_places:
        for row in primary_places["frame"].head(10).to_dict("records"):
            place_rows.append([str(int(row["rank"])),row["attraction"],row["neighbourhood"],fmt(row["hotels_within_1km"],0),money(row["cheapest_nearby_nightly"])])
    page(7,"Task 8 - places to visit",[
        p("The Overpass query covers museums, galleries, viewpoints, zoos, aquariums, theme parks, tourism attractions and named parks. Nodes supply coordinates directly; ways/relations use out center. The current response yields " + str(attraction_count) + " named, geographically joined places after validation and documented duplicate handling."),
        table(["Rank","Attraction","Community","Hotels <1 km","Lowest nearby quote"],place_rows,[44,178,105,65,76],small=True),Spacer(1,8),
        p("Attraction score = 0.25 x Wikipedia/Wikidata indicator + 0.35 x lower-incident component + 0.40 x nearby-hotel component. Counts are min-max normalized within the candidate table; constant columns receive 0.5. Unknown incident context is not treated as zero."),
        p("Nearby-hotel counts include retrieved hotels even if their quote is unavailable; the cheapest nearby quote uses only valid positive prices. Category preferences filter the recommendation candidates. If dated hotel context is absent, the attraction score explicitly omits and renormalizes that component."),
        p("The displayed table uses the first available Task 8 scenario and its exact hotel dates. A tagged Wikipedia or Wikidata reference is a rubric-approved proxy; it is not proof an article was separately fetched. OSM centres may not be entrances, and coverage can be incomplete.","small"),
        source_line((relative(primary_places["path"]) if primary_places else "Task 8 output pending") + "; corresponding t8_provenance JSON; © OpenStreetMap contributors (ODbL), https://www.openstreetmap.org/copyright."),
    ])

    # 8. Neighbourhoods and second month.
    area_rows=[]
    for month,record in sorted(places.items())[:2]:
        areas=record["areas"]
        if not areas.empty:
            eligible=areas[bool_series(areas.eligible_for_stay)].head(5)
            for row in eligible.to_dict("records"):
                area_rows.append([calendar.month_abbr[month],row["neighbourhood"],fmt(row["attraction_count"],0),fmt(row["month_avg"],1),fmt(row["hotels_within_budget"],0),money(row["median_nightly"])])
    scenario_rows=[]
    for record in hotels:
        frame,query=record["frame"],record["query"]
        scenario_rows.append([query["check_in"]+" to "+query["check_out"],str(len(frame)),str(int(frame.cheapest_nightly.notna().sum())),money(query["max_price_per_night"])])
    page(8,"Task 8 - neighbourhood context",[
        p("Each community receives attraction counts, chosen-month average reported incidents, the count of returned hotel quotes within budget and their median nightly quote. Stay eligibility requires known incident context, at least one matching attraction and at least one affordable returned hotel."),
        table(["Month","Community","Places","Incidents avg.","Hotels in budget","Median nightly"],area_rows or [["Pending"]*6],[47,120,45,86,78,92],small=True),Spacer(1,8),
        p("Neighbourhood score = 0.40 x matching-attraction component + 0.30 x lower-incident component + 0.30 x affordable-hotel component. Components are min-max normalized; constant inputs receive 0.5. Eligible areas sort by score, then name. If fewer than five qualify, the system discloses that shortage."),
        table(["Actual hotel stay scenario","Properties","With quotes","Budget/night"],scenario_rows or [["Pending"]*4],[246,66,78,78],small=True),Spacer(1,8),
        p("Two-month coverage: " + ("the current files contain complete attraction and neighbourhood data for " + ", ".join(calendar.month_name[m] for m in sorted(places)) + "." if len(places)>=2 else "only one complete Task 8 month is currently present; the second scenario is pending and will be read on the next report build."),"small"),
        p("Grounded Task 8 prose is still labelled unavailable when no successful Groq run is recorded. The data tables are real calculations, not generated model estimates. Receiving a high planning score does not imply an area is safe or a lower-scoring community is dangerous.","small"),
        source_line("t8_neighbourhoods_<month>.csv; t8_provenance_<month>.json; t4_provenance.json; outputs/scenarios/*/t4_provenance.json. Prices apply only to the exact stays shown."),
    ])

    # 9. Chat and prompts.
    page(9,"Task 5 - request and answer checks",[
        p("The required main model is openai/gpt-oss-120b on Groq. Each call sends system rules and a user payload through the chat endpoint at temperature 0. The request extractor returns exactly the fields below; code validates them before any task execution."),
        table(["Field","Accepted meaning / validation"],[
            ["city","Chicago or null for an implicit city; explicitly unsupported cities are declined."],
            ["check_in","Explicit ISO future date within the booking window; unclear dates require clarification."],
            ["nights / guests","Positive bounded integers; bool is not accepted as an integer; one-room adult scope."],
            ["max_price_per_night","Finite positive USD budget or null until supplied."],
            ["month","Integer 1-12; must agree with an explicit check-in date when both are supplied."],
            ["preferences","List of short strings; supplied preferences are retained and supported categories affect ranking."],
        ],[137,331],small=True),Spacer(1,8),
        p("Month-only outlook and places requests need no booking dates. Hotel searches clarify missing stay details; community recommendations can disclose matching saved reference dates. Session state retains the conversation and collected fields over Streamlit reruns; a reset starts a fresh conversation. A separate disk response cache prevents repeat network work."),
        heading("Prompt catalog and grounding"),
        p("Exact current system prompts are preserved in docs/PROMPT_CATALOG.md, generated directly from source constants. The extraction prompt prohibits guessed dates and extra JSON keys. The answer prompt permits only verified facts, responsible incident wording, exact stay context and qualified price claims. Task 2 and Task 8 pass structured rows rather than model memory."),
        p("The shared number check compares values in the explanation with verified CSV/JSON values, preserving signs and separators. Failed explanations are retried, then withheld in favor of tables. Membership is not semantic proof: a real number can still be attached to the wrong record or an unsupported qualitative claim."),
        callout("Live conversation evidence remains pending", "Automated schema and UI tests use disclosed test doubles. They are not the required five actual Task 5 conversations. Run the configured main model, include a missing-field exchange and an out-of-scope request, and export the full application turns.",True),
        source_line("src/assistant.py; src/grounded.py; src/numcheck.py; app.py; docs/PROMPT_CATALOG.md. Groq: https://console.groq.com/docs/openai."),
    ])

    # 10. Best months.
    month_rows=[]
    for row in temps.to_dict("records"):
        month_rows.append([str(int(row["rank"])),calendar.month_name[int(row["month"])],fmt(row["avg_temp_f"],2),fmt(row["distance_from_70f"],2),fmt(row["avg_incidents"],1),fmt(row["score"],4)])
    page(10,"Task 6 - historical month comparison",[
        p("The helper uses all valid daily Chicago temperatures in 2020-2024 and the citywide incident total for each month of 2022-2024. It averages daily temperature observations for each calendar month, sums community incidents per year/month, then averages those city totals across the three years."),
        table(["Rank","Month","Temp. F","Distance to 70F","Incidents avg.","Score"],month_rows,[44,96,66,88,102,72],small=True),Spacer(1,9),
        p("Score = 0.60 x minmax(abs(avg_temp_f - 70)) + 0.40 x minmax(avg_incidents). Lower is preferred; ties use month order. Min-max scaling uses all twelve months; a constant criterion contributes zero penalty. Ranking uses unrounded values."),
        p("The 60/40 split gives comfortable weather a modest preference while retaining reported-count seasonality. These weights are a team choice requiring review, not fitted risk probabilities. The real current rule ranks June, September and May first."),
        p("Invalid/sentinel temperatures are excluded with a recorded count, duplicate daily dates are rejected, and every historical year/month must remain represented. Incident grids must include zero-count months. The supplied data has no missing Chicago temperatures or -99 sentinels."),
        source_line("outputs/t6_best_months.csv; data/city_temperature.csv; neighbourhood_month.parquet; src/best_months.py; tests/test_best_months.py. Task 6 is Abhinav's planned ownership; the helper was added for integration review."),
    ])

    # 11. Evaluation and limitations.
    live_logs=[]
    for path in config.APP_CHAT_LOG_DIR.glob("*.json") if config.APP_CHAT_LOG_DIR.exists() else []:
        obj=load_json(path)
        if obj.get("scope")=="live_application":live_logs.append(obj)
    eval_frame=load_csv(config.OUTPUTS/"t7_evaluation.csv")
    validation_text="No consolidated validation_results.json was available at build time; use the saved test report and rerun the test suite."
    if validation:
        suites = validation.get("junit_suites", [])
        total_cases = sum(int(suite.get("tests", 0)) for suite in suites)
        failures = sum(int(suite.get("failures", 0)) + int(suite.get("errors", 0)) for suite in suites)
        app_check = validation.get("app_integration", {})
        validation_text = (
            f"Recorded validation: {validation.get('pytest_passed', 'unreported')} tests and "
            f"{validation.get('pytest_subtests_passed', 'unreported')} subtests passed; "
            f"{total_cases} JUnit cases, {failures} failures/errors. Real-cache AppTest used "
            f"{app_check.get('api_stats', {}).get('api_calls', 'unreported')} API calls; map table sizes were "
            + ", ".join(str(value) for value in app_check.get("map_table_row_counts", []))
            + ". Browser tile rendering was not visually verified: the separate cloud browser could not reach the local app. No UI screenshot was fabricated. These checks do not measure live LLM accuracy."
        )
    page(11,"Evaluation status and technical limits",[
        table(["Evidence","Current status","What remains"],[
            ["Task 3: two providers, with/without data","Pending actual result files" if not (config.OUTPUTS/"t3_metrics.txt").exists() else "Files present; team interpretation required","Spearman, real top-five overlap, median percentage error, missing/invented areas; report actual conclusions."],
            ["Task 5: five complete conversations",f"{len(live_logs)} live_application log file(s) present; count alone is not proof","Confirm successful real extraction, full turns, one missing-field exchange and one decline."],
            ["Task 7: at least 20 requests",f"{len(eval_frame)} evaluation row(s) available","Human labels must predate execution; report extraction, check, follow-up/decline, latency and API calls."],
            ["Automated implementation checks","Geometry/cache/hotel/place/schema/UI tests supplied","Retain actual test output, run in a fresh folder, and separate mocks from live provider evidence."],
        ],[140,130,198],small=True),Spacer(1,9),
        p(validation_text,"small"),
        heading("Verified implementation behaviors"),
        p("Targeted tests cover polygon holes and boundaries, haversine distances, exact-request cache identity, stale fallback, unavailable price handling, budget joins, stateful chat validation and map marker colors. UI tests verify a budget change does not reload attractions, a March view does not silently reuse July quotes, and unknown prices remain blank."),
        heading("Limits that affect interpretation"),
        p("Raw incident counts are not adjusted for area size, visitors, population or reporting behavior; monthly totals also vary with month length. Hotel sampling can favor popular areas and miss an affordable alternative. OSM coverage and duplicate heuristics are imperfect, and representative centres are not guaranteed entrances. No route travel time, child-occupancy pricing, payment or reservation is implemented."),
        p("The original Task 1 bounding-box city check and missing original incident retrieval date still require partner review. A passing number-membership check cannot establish that every association or qualitative sentence is true. Do not replace these limits with an unmeasured accuracy claim."),
        source_line("tests/; outputs/data_verification.json; current Task 3/5/7 file inventory; assignment Tasks 3, 5, 7 and demo requirements."),
    ])

    # 12. Responsible use / contributions.
    page(12,"Responsible use and team completion",[
        heading("Interpret reports without stigmatizing communities"),
        p("Police reports are an administrative record, not a direct measure of a visitor's personal risk. Under-reporting, enforcement and reporting practices, exposure and community-area size can change counts. SafeStay therefore describes reported incidents, never assigns inherent safety labels to residents, and does not use demographic fields."),
        p("Rankings can influence where visitors spend money and can reinforce stereotypes. The interface states its ingredients, shows the underlying numbers, exposes inventory gaps and treats its scores as adjustable planning preferences. A lower count is not a safety guarantee; a lower recommendation rank is not a judgement about the people who live there."),
        heading("Service use and data handling"),
        p("The project uses free services without payment or real booking flows, reads credentials from environment variables, caches responses and throttles requests. OSM data is credited to its contributors with an ODbL link; distributing derived data retains that attribution. Provider and map-tile terms still apply. The team should verify applicable current account terms before the demo; no unperformed terms review is claimed."),
        table(["Contributor / scope","Evidence and remaining review"],[
            ["Abhinav: planned Tasks 1/2/3/6/7","Supplied Task 1/2 code and outputs establish current baseline. Task 3/7 results and final interpretation remain to merge; review the Task 6 helper."],
            ["Sarah: planned Tasks 4/5/8","ChatGPT-assisted cache, geometry, API/application integration, tests and documentation. Sarah's personal understanding and manual checks must be completed and described accurately."],
            ["Both: final report, disclosure, demo","Confirm contribution details, add actual AI PDFs, complete live results and rehearse the exact submitted code on the laptop."],
        ],[155,313],small=True),Spacer(1,8),
        callout("Submission and demo gate", "Final archive: Group53-Chicago-GP2.zip. Include source, README, every required output, final report plus AI appendix, complete AI-chat PDFs and cache under 200 MB (otherwise a link). Exclude real keys and full raw incident data. Missing the required live demo yields zero for the project.",True),
        source_line("Assignment pp. 2, 6-8; CONVENTIONS.md; supplied partner snapshot; development history. OSM: https://www.openstreetmap.org/copyright."),
    ])

    # 13-14. Exact currently implemented prompts. Task 3 remains pending.
    prompt_by_name = {name: value for source, name, value in prompts}
    page(13,"Runtime prompts - extraction",[
        p("Exact current source text is reproduced below without executing a model. Prompt presence does not prove a successful live run; the catalog preserves original line breaks.","small"),
        heading("src/assistant.py: EXTRACTION_SYSTEM"),
        p(prompt_by_name["EXTRACTION_SYSTEM"],"mono"),
        heading("User message and validation boundary"),
        p('The user message is a JSON object with today (the current local date), application_city (Chicago), prior_fields (already validated conversation fields), and new_message (the traveler\'s exact text). It is serialized with json.dumps(..., ensure_ascii=False). The returned JSON must contain exactly the seven fields; dates, types, bounds and conflicting values are checked in Python.',"small"),
        heading("Task 2 user-introduction template"),
        p(task2_intro_template(),"small"),
        p("Here {name} is the selected month. Task 3 prompts for both providers, with and without data, remain pending; no absent prompt or result is reconstructed.","caption"),
        source_line("src/assistant.py: extract_request and validate_request; docs/PROMPT_CATALOG.md. This is runtime-model documentation, separate from the development AI-use appendix."),
    ])
    page(14,"Runtime prompts - grounded answers",[
        heading("src/assistant.py: ANSWER_SYSTEM"),
        p(prompt_by_name["ANSWER_SYSTEM"],"mono"),
        heading("src/t2_run.py: SYSTEM"),
        p(prompt_by_name["SYSTEM"],"mono"),
        heading("src/config.py: T8_SUMMARY_SYSTEM"),
        p(prompt_by_name["T8_SUMMARY_SYSTEM"],"mono"),
        heading("src/config.py: T8_SUMMARY_INTRO (user message)"),
        p(prompt_by_name["T8_SUMMARY_INTRO"],"mono"),
        p("Grounded calls append VERIFIED DATA (CSV or JSON): followed by the actual source rows. A failed check adds: Your previous answer used numbers not in the data: {missing}. Use only numbers from the data. The full user-message templates and their source locations are in docs/PROMPT_CATALOG.md.","small"),
        source_line("src/assistant.py; src/t2_run.py; src/config.py; src/grounded.py. Task 5 uses 'Answer the traveler from these results.'; the outlook page uses 'Explain the monthly outlook from these rows.'"),
    ])

    # 15. AI appendix.
    page(15,"AI use disclosure - working appendix",[
        p("This appendix concerns AI tools used while building the project. The Groq model inside SafeStay is a separate runtime component evaluated in the main report. This draft does not claim the students personally performed every automated check."),
        table(["Tool / member","Use and affected work","Verification status"],[
            ["ChatGPT / Sarah","Read rubric and partner conventions; develop cache.py, geo.py, hotel/place modules, assistant/app integration, numerical-check changes, Task 6 helper, tests, README/docs/report generation.","Automated tests and real public-API runs are documented separately. Sarah must review, understand and explain the final code and confirm her own manual checks."],
            ["ChatGPT multi-agent assistance / Sarah","Parallel API research, rubric/data checks, cache/geography, hotel/places implementation, data/helper/documentation work and independent UI checks.","Record this as development assistance; do not describe generated code or test execution as unaided student work."],
            ["Claude / Abhinav (reported in screenshot)","The partner's screenshot says Claude proposed the task split. Additional actual uses, affected files and checks must be supplied by Abhinav.","Pending Abhinav's complete tool-use details and original full chats; no missing history was reconstructed."],
            ["Other tools / any member","Add every additional relevant assistant or code-completion tool actually used.","Member confirmation pending. Absence of a listed tool is not a claim that no other tool was used."],
        ],[111,203,154],small=True),Spacer(1,10),
        heading("Required complete transcripts"),
        p("Save each actual development conversation from its first message through its last, without removing or editing anything. Use the browser's print-to-PDF action and check that long code blocks and the final messages are present. Store one PDF per chat in ai_transcripts/ using Member-Tool-Number.pdf."),
        p("For this conversation, use Sarah-ChatGPT-01.pdf after the work is finished, unless that number is already used. Abhinav must provide his own Claude and other chats. This appendix is a disclosure draft, not a substitute for those complete original transcripts."),
        callout("Do not fabricate evidence", "Do not synthesize a transcript, reconstruct missing messages, invent successful model answers, or assert a student personally checked something that only an automated process checked. Add the actual evidence before final submission.",True),
    ],kicker="AI USE APPENDIX / NOT INCLUDED IN BODY PAGE COUNT")

    # 16. AI appendix evidence ledger.
    ai_pdfs=list(config.AI_TRANSCRIPTS_DIR.glob("*.pdf")) if config.AI_TRANSCRIPTS_DIR.exists() else []
    page(16,"Disclosure evidence and reproducibility",[
        table(["Artifact","What it proves","Current treatment"],[
            ["Development AI chat PDFs","Original full assistance conversations","Present count: "+str(len(ai_pdfs))+". Completeness and member coverage require human inspection."],
            ["t5_transcripts.md","Actual SafeStay user/application conversations","Separate requirement. Mocked test transcripts and development chat PDFs do not replace it."],
            ["API response cache","Actual retrieved data, original receipt times, repeat-request reuse","Include timestamped responses. Price snapshots retain exact dates and occupancy."],
            ["Test output / validation JSON","Observed behavior of the implementation under stated tests","Does not establish live LLM accuracy, Task 7 hand-label timing or demo attendance."],
            ["PROMPT_CATALOG.md","Exact runtime system prompts extracted from current source","Regenerated with this report; user payload construction is referenced alongside it."],
        ],[136,165,167],small=True),Spacer(1,11),
        heading("Rebuild this draft from the current outputs"),
        p("python scripts/build_report.py\npython src/submission_check.py --report report/Group53-Chicago-Report-DRAFT.pdf","mono"),
        p("The builder reads source CSV/JSON/Parquet files without making API calls and preserves the DRAFT label. A new scenario or completed validation output will be reflected on the next build. The page count is fourteen body pages plus this two-page AI appendix. A separate layout check renders each page before delivery."),
        heading("Before converting the draft into the final report"),
        p("Merge the actual Task 3 and Task 7 outputs and interpretation; confirm at least five complete successful application conversations; complete the original incident retrieval date and city-boundary review; replace pending member/disclosure entries with actual information; inspect every transcript PDF; and update the contribution table to match the final work."),
        p("The required live demo uses the submitted version. Rehearse the month outlook, live and cached hotel search, nearby choices, best months and model comparison, map recommendations and unseen questions. Every member should be able to explain every submitted module."),
        source_line("Assignment AI Use Disclosure and Live Demo sections; docs/DEMO_GUIDE.md; docs/SARAH_HANDOFF.md. Draft generated " + stamp + "."),
    ],kicker="AI USE APPENDIX / EVIDENCE INVENTORY")

    destination.parent.mkdir(parents=True,exist_ok=True)
    ReportDoc(destination,built_at).build(stories)
    from pypdf import PdfReader
    reader=PdfReader(destination)
    if len(reader.pages)!=TOTAL_PAGES:
        raise RuntimeError(f"Expected {TOTAL_PAGES} pages, found {len(reader.pages)}")
    metadata={"generated_at":built_at.isoformat(),"draft":True,"body_pages":BODY_PAGES,"ai_appendix_pages":TOTAL_PAGES-BODY_PAGES,
              "pdf":relative(destination),"hotel_scenarios":[record["query"] for record in hotels],
              "task8_months":sorted(places),"prompt_count":len(prompts),
              "source_scope":"Current local outputs; imported partner Spark aggregates structurally verified, not rerun; pending evidence is not invented."}
    (destination.parent/"report_build.json").write_text(json.dumps(metadata,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(metadata,indent=2))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",type=Path,default=ROOT/"report"/"Group53-Chicago-Report-DRAFT.pdf")
    args=parser.parse_args()
    build(args.output)
