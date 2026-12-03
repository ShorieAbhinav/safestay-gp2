"""Refresh Task 8 explanations from saved facts; failures return a nonzero exit."""
import argparse
import calendar
from datetime import datetime, timezone
import json
import math
from pathlib import Path

import config
from facts import load_saved_hotels
from outlook import outlook
from places import PlacesService, generate_task8_summary, rank_places, write_places_outputs


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--months", nargs="+", type=int, required=True,
                        help="Supply at least two different months for the full Task 8 requirement.")
    parser.add_argument("--budget", type=float, default=config.APP_DEFAULT_BUDGET)
    parser.add_argument("--offline", action="store_true", help="Allow only exact cached model responses as well as cached source data.")
    parser.add_argument("--output-dir", type=Path, default=config.OUTPUTS)
    args = parser.parse_args(argv)
    if any(month not in config.MONTHS for month in args.months):
        parser.error("Months must be 1 through 12.")
    if not math.isfinite(args.budget) or args.budget <= 0:
        parser.error("Budget must be positive and finite.")
    months = list(dict.fromkeys(args.months))
    args.output_dir.mkdir(parents=True, exist_ok=True)
    records = []
    source, service_error = None, None
    service = PlacesService(offline=True)
    try:
        source = service.attractions()
    except Exception as exc:
        service_error = type(exc).__name__
    for month in months:
        row = {"month": month, "status": "fallback"}
        try:
            if source is None:
                row.update(stage="source_data", reason="Cached attraction data could not be loaded.", error_type=service_error)
                records.append(row)
                continue
            hotels = load_saved_hotels(month)
            if hotels is None:
                row.update(stage="source_data", reason="No saved hotel search matches this month; prepare dated quotes first.")
                records.append(row)
                continue
            result = rank_places(source, hotels["hotels"], outlook(month), month, args.budget)
            result["warnings"].extend(service.warnings)
            paths = write_places_outputs(result, args.output_dir, summary_callback=lambda data: generate_task8_summary(data, offline=args.offline))
            provenance_path = args.output_dir / config.T8_PROVENANCE_PATTERN.format(month=calendar.month_name[month].lower())
            grounding = json.loads(provenance_path.read_text(encoding="utf-8"))["grounding"]
            row.update(status=grounding["status"], grounding=grounding, summary_file=paths[2].name,
                       provenance_file=provenance_path.name, attraction_rows=len(result["attractions"]),
                       neighbourhood_rows=len(result["neighbourhoods"]))
        except Exception as exc:
            row.update(stage="generation_or_output", reason="Task 8 generation did not complete for this month.", error_type=type(exc).__name__)
        records.append(row)
    passed_months = [row["month"] for row in records if row["status"] == "passed"]
    passed = len(passed_months) == len(months)
    status = {"schema_version": config.T8_GROUNDING_SCHEMA_VERSION,
              "checked_at": datetime.now(timezone.utc).isoformat(), "requested_months": months,
              "passed_months": passed_months, "all_requested_passed": passed,
              "two_month_requirement_met_in_this_run": len(passed_months) >= 2,
              "source_data_mode": "cache_only", "model_mode": "cache_only" if args.offline else "cache_or_live",
              "results": records}
    destination = args.output_dir / config.T8_REFRESH_STATUS_NAME
    destination.write_text(json.dumps(status, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps(status, ensure_ascii=False, indent=2, allow_nan=False), flush=True)
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
