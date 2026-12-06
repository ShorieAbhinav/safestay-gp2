"""Check submission evidence without mistaking file presence for project completion."""

from __future__ import annotations

import argparse
import calendar
import json
import re
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

import config
from best_months import calculate_best_months
from evidence import verify_task8_grounding


def check_submission(root: Path | str = config.ROOT, report: Path | str | None = None) -> dict:
    root = Path(root).resolve()
    outputs = root / config.OUTPUTS.relative_to(config.ROOT)
    checks = []

    def add(name, status, detail):
        checks.append({"check": name, "status": status, "detail": detail})

    def read_csv(name):
        path = outputs / name
        if not path.is_file():
            return None
        try:
            return pd.read_csv(path)
        except (OSError, ValueError, pd.errors.ParserError) as exc:
            add(name + " readable", "failed", type(exc).__name__)
            return None

    for relative in config.SUBMISSION_REQUIRED_OUTPUTS:
        path = outputs / relative
        good = path.is_file() and path.stat().st_size > 0
        add(relative, "pass" if good else "missing", "Present and nonempty" if good else "Required output not present or empty")
    for relative in ("README.md", ".env.example", "app.py"):
        path = root / relative
        good = path.is_file() and path.stat().st_size > 0
        add(relative, "pass" if good else "missing", "Present and nonempty" if good else "Required project file not present or empty")

    incident_path = outputs / config.NEIGHBOURHOOD_MONTH.name
    temperature_path = root / config.TEMPERATURE_FILE.relative_to(config.ROOT)
    if incident_path.is_file() and temperature_path.is_file():
        try:
            incidents = pd.read_parquet(incident_path)
            expected = calculate_best_months(pd.read_csv(temperature_path), incidents)
            area_count = incidents[config.INCIDENT_COLUMNS["neighbourhood"]].nunique()
            good = area_count == config.EXPECTED_NEIGHBOURHOODS
            add("Processed data contract", "pass" if good else "failed", f"Valid complete year/month grid; {area_count} community areas")
            supplied = read_csv(config.T6_OUTPUT.name)
            if supplied is not None:
                cols = list(config.BEST_MONTHS_COLUMNS)
                missing_cols = set(cols) - set(supplied.columns)
                if missing_cols:
                    raise ValueError("Task 6 missing expected columns")
                pd.testing.assert_frame_equal(
                    expected[cols].reset_index(drop=True),
                    supplied[cols].reset_index(drop=True),
                    check_dtype=False, atol=0.000002, rtol=0.000002,
                )
                add("Task 6 reproducibility", "pass", "Twelve ranked months agree with recomputation from supplied sources")
        except (OSError, ValueError, AssertionError, KeyError) as exc:
            add("Processed data / Task 6 verification", "failed", str(exc))
    else:
        add("Processed data / temperature input", "missing", "Both the processed incident Parquet and supplied temperature CSV are needed")

    month_names = {name.lower(): month for month, name in enumerate(calendar.month_name) if name}
    monthly_sets = {}
    monthly_paths = {}
    for prefix in config.SUBMISSION_MONTHLY_PREFIXES:
        suffix = ".md" if "summary" in prefix else ".csv"
        files = list(outputs.glob(prefix + "_*" + suffix))
        recognized = {}
        for path in files:
            value = path.stem[len(prefix) + 1:].lower()
            month = month_names.get(value)
            if month is None and value.isdigit() and int(value) in config.MONTHS:
                month = int(value)
            if month is not None and path.stat().st_size > 0:
                recognized[month] = path
        monthly_sets[prefix] = set(recognized)
        monthly_paths[prefix] = recognized
        add(prefix + " months", "pass" if len(recognized) >= 2 else "missing", f"Found {len(recognized)} distinct month(s); two required")
        if prefix == "t8_attractions":
            for month, path in recognized.items():
                table = read_csv(path.name)
                if table is not None:
                    name_col = next((c for c in ("attraction", "name") if c in table.columns), None)
                    lat_col = next((c for c in ("lat", "latitude") if c in table.columns), None)
                    lon_col = next((c for c in ("lon", "longitude") if c in table.columns), None)
                    valid = len(table) >= config.ATTRACTION_MIN_COUNT and all((name_col, lat_col, lon_col))
                    if valid:
                        valid = table[name_col].notna().all() and pd.to_numeric(table[lat_col], errors="coerce").between(-90, 90).all() and pd.to_numeric(table[lon_col], errors="coerce").between(-180, 180).all()
                    add(path.name + " coverage", "pass" if valid else "failed", f"{len(table)} records; requires at least {config.ATTRACTION_MIN_COUNT} named attractions with valid coordinates")
    for task, prefixes in (("Task 2", ("t2_outlook", "t2_summary")), ("Task 8", ("t8_attractions", "t8_neighbourhoods", "t8_summary"))):
        common = set.intersection(*(monthly_sets[p] for p in prefixes))
        add(task + " matching month outputs", "pass" if len(common) >= 2 else "missing", f"Complete sets for {len(common)} distinct month(s)")

    verified_t8 = 0
    for month in sorted(set.intersection(*(monthly_sets[p] for p in ("t8_attractions", "t8_neighbourhoods", "t8_summary")))):
        attraction_path = monthly_paths["t8_attractions"][month]
        prefix, suffix = config.T8_ATTRACTIONS_PATTERN.split("{month}")
        token = attraction_path.name[len(prefix):-len(suffix)]
        provenance = outputs / config.T8_PROVENANCE_PATTERN.format(month=token)
        passed, reason = verify_task8_grounding(provenance, monthly_paths["t8_summary"][month],
            [attraction_path, monthly_paths["t8_neighbourhoods"][month]], month, root=root)
        add(f"Task 8 {calendar.month_name[month]} grounding evidence", "pass" if passed else "failed", reason)
        verified_t8 += int(passed)
    add("Task 8 checked model summaries", "pass" if verified_t8 >= 2 else "missing",
        f"{verified_t8} month(s) have summaries matching real cached provider responses, unchanged output files and an independent numerical check; two required")

    hotels = read_csv(config.T4_HOTELS_FILE.name)
    if hotels is not None:
        required = {"hotel_key", "hotel", "lat", "lon", "neighbourhood", "cheapest_site", "cheapest_nightly", "total_stay", "retrieved_at", "from_cache"}
        missing = required - set(hotels.columns)
        valid = not missing and hotels.hotel_key.nunique() >= config.HOTEL_MIN_COUNT
        if valid:
            valid = hotels.hotel.notna().all() and pd.to_numeric(hotels.lat, errors="coerce").between(-90, 90).all() and pd.to_numeric(hotels.lon, errors="coerce").between(-180, 180).all()
        add("Task 4 hotel coverage", "pass" if valid else "failed", f"{len(hotels)} rows; missing columns: {sorted(missing)}")
        if not missing:
            priced = pd.to_numeric(hotels.cheapest_nightly, errors="coerce").gt(0)
            timestamps = pd.to_datetime(hotels.loc[priced, "retrieved_at"], errors="coerce", utc=True)
            add("Task 4 price evidence", "pass" if priced.any() and timestamps.notna().all() else "failed", f"{int(priced.sum())} positively priced hotels; each priced row needs retrieval time")
    nearby = read_csv(config.T4_NEARBY_FILE.name)
    if nearby is not None:
        chosen = next((c for c in ("selected_hotel_key", "reference_hotel_key", "chosen_hotel_key") if c in nearby.columns), None)
        count = nearby[chosen].nunique() if chosen else 0
        add("Task 4 two nearby examples", "pass" if count >= 2 else "failed", f"Nearby alternatives recorded for {count} selected hotels")

    evaluation = read_csv("t7_evaluation.csv")
    if evaluation is not None:
        add("Task 7 request coverage", "pass" if len(evaluation) >= config.SUBMISSION_MIN_EVALUATION_REQUESTS else "failed", f"{len(evaluation)} requests; at least {config.SUBMISSION_MIN_EVALUATION_REQUESTS} required")
    transcripts = outputs / config.T5_TRANSCRIPTS_FILE.name
    if transcripts.is_file():
        text = transcripts.read_text(encoding="utf-8")
        sessions = re.findall(r"^##\s+Conversation\b.*$", text, flags=re.MULTILINE | re.IGNORECASE)
        add("Task 5 conversation count", "pass" if len(sessions) >= config.SUBMISSION_MIN_CONVERSATIONS else "failed", f"{len(sessions)} conversation headings; at least {config.SUBMISSION_MIN_CONVERSATIONS} complete real conversations required")
        log_dir = root / config.APP_CHAT_LOG_DIR.relative_to(config.ROOT)
        eligible = []
        statuses = set()
        for log_path in log_dir.glob("*.json") if log_dir.is_dir() else []:
            try:
                log = json.loads(log_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if log.get("scope") != "live_application":
                continue
            messages = log.get("messages", [])
            assistant_turns = [m for m in messages if isinstance(m, dict) and m.get("role") == "assistant"]
            turn_statuses = {m.get("status") for m in assistant_turns}
            has_model_evidence = any(
                isinstance(m.get("llm_metadata"), dict)
                and m["llm_metadata"].get("provider") in config.LLM_ENDPOINTS
                for m in assistant_turns
            )
            terminal = bool(turn_statuses & {"answered", "table_only", "declined"})
            if terminal and (has_model_evidence or "declined" in turn_statuses):
                eligible.append(log.get("id", log_path.stem))
                statuses.update(turn_statuses)
        if eligible:
            good = len(eligible) >= config.SUBMISSION_MIN_CONVERSATIONS
            add("Task 5 live execution evidence", "pass" if good else "failed", f"{len(eligible)} completed live_application sessions with model evidence or an actual deterministic decline")
            add("Task 5 required scenarios", "pass" if {"follow_up", "declined"}.issubset(statuses) else "failed", "Requires a missing-field follow-up and an out-of-scope decline in the actual sessions")
        else:
            add("Task 5 live execution evidence", "review", "No matching live_application execution logs; manually verify the supplied transcripts came from actual runs, not mocked tests")
        add("Task 5 transcript authenticity", "review", "Verify complete turns and model metadata; JSON labels alone cannot prove authenticity. Unit-test fixtures do not satisfy this requirement")

    report_path = Path(report) if report else root / config.REPORT_FILE.relative_to(config.ROOT)
    if not report_path.is_absolute():
        report_path = root / report_path
    if not report_path.is_file():
        add("Report PDF", "missing", f"Expected report: {report_path.relative_to(root) if report_path.is_relative_to(root) else report_path.name}")
    else:
        try:
            from pypdf import PdfReader
            reader = PdfReader(report_path)
            pages = [page.extract_text() or "" for page in reader.pages]
            appendix = next((i for i, text in enumerate(pages) if re.search(r"(?im)^\s*(?:appendix[^\n]*[:\-]\s*)?AI (?:USE|ASSISTANCE) (?:DISCLOSURE|APPENDIX)\s*$", text)), None)
            if appendix is None:
                add("Report length / AI appendix", "review", f"{len(pages)} pages; identify the appendix boundary manually to confirm 10-15 body pages")
            else:
                good = config.SUBMISSION_MIN_REPORT_PAGES <= appendix <= config.SUBMISSION_MAX_REPORT_PAGES
                add("Report body length", "pass" if good else "failed", f"{appendix} body pages and {len(pages) - appendix} appendix page(s)")
            draft = "draft" in report_path.stem.lower() or bool(re.search(r"(?im)^\s*(?:DRAFT|INCOMPLETE REPORT|NOT READY FOR SUBMISSION)\b", "\n".join(pages)))
            add("Report final status", "failed" if draft else "review", "Report is explicitly a draft" if draft else "Confirm results, retrieval dates, contribution table, responsible use, and full prompts match the actual runs")
        except Exception as exc:
            add("Report PDF inspection", "review", "Could not inspect PDF: " + type(exc).__name__)

    ai_dir = root / config.AI_TRANSCRIPTS_DIR.relative_to(config.ROOT)
    ai_files = list(ai_dir.glob("*.pdf")) if ai_dir.is_dir() else []
    valid_names = [p for p in ai_files if re.fullmatch(r".+-.+-\d+\.pdf", p.name) and p.stat().st_size > 0]
    add("Development AI transcript PDFs", "pass" if valid_names else "missing", f"{len(valid_names)} nonempty PDFs with Member-Tool-Number filenames")
    add("Development AI disclosure completeness", "review", "Each member must include every unedited AI chat from first to last message, confirm long code blocks are present, and document non-chat tools in the report appendix")
    cache = root / "cache"
    # cache/chicago_raw holds the raw incident pages, which are excluded from the archive (see the raw data check).
    cache_files = [p for p in cache.rglob("*") if p.is_file() and "chicago_raw" not in p.relative_to(cache).parts] if cache.is_dir() else []
    cache_bytes = sum(p.stat().st_size for p in cache_files)
    api_cache = root / config.CACHE_DIR.relative_to(config.ROOT)
    timestamped_responses = 0
    for path in api_cache.rglob("*.json") if api_cache.is_dir() else []:
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(payload, dict) and payload.get("retrieved_at"):
                timestamped_responses += 1
        except (OSError, ValueError):
            continue
    add("API response cache", "pass" if timestamped_responses and cache_bytes < config.SUBMISSION_CACHE_MAX_BYTES else "missing", f"{cache_bytes} bytes, {timestamped_responses} timestamped response records; include cache below size limit, otherwise provide an accessible link")
    if (root / ".env").is_file():
        add("Local secrets exclusion", "review", "Local .env exists; exclude it from the submission archive. Never print its contents.")
    env_example = root / ".env.example"
    if env_example.is_file():
        entries = [line for line in env_example.read_text().splitlines() if line.strip() and not line.lstrip().startswith("#")]
        nonempty = [line.split("=", 1)[0].strip() for line in entries if "=" in line and line.split("=", 1)[1].strip().strip("\"'")]
        add("Empty example credentials", "failed" if nonempty else "pass", "Nonempty variables: " + ", ".join(nonempty) if nonempty else "All .env.example values are empty")
    raw_paths = [root / "data" / "raw", root / "cache" / "chicago_raw"]
    has_raw = any(p.is_dir() and any(p.rglob("*")) for p in raw_paths)
    add("Raw incident data exclusion", "review" if has_raw else "pass", "Exclude full raw incident data from archive" if has_raw else "No full raw incident data directories found")
    add("Task 7 hand-label provenance", "review", "Correct request JSON must have been hand-labelled before model execution; verify extraction, number-check, follow-up/decline, latency and API-call metrics")
    add("Live demo", "review", "Confirm the scheduled in-person demo and rehearse the exact submitted version on the team's laptop; attendance cannot be verified by this script")
    blockers = [c for c in checks if c["status"] in {"failed", "missing"}]
    return {
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "scope": "File, schema, count, and reproducibility checks; not a guarantee of grading or a substitute for manual disclosure/demo verification.",
        "automated_checks_passed": not blockers,
        "blocking_checks": len(blockers),
        "manual_review_checks": sum(c["status"] == "review" for c in checks),
        "checks": checks,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=config.ROOT)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    result = check_submission(args.root, args.report)
    destination = args.root / config.SUBMISSION_CHECK_FILE.relative_to(config.ROOT)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    for check in result["checks"]:
        print(f"[{check['status'].upper()}] {check['check']}: {check['detail']}")
    print(f"\nBlocking checks: {result['blocking_checks']}; manual review checks: {result['manual_review_checks']}")
    print(f"Saved {destination}")
    raise SystemExit(0 if result["automated_checks_passed"] else 1)


if __name__ == "__main__":
    main()
