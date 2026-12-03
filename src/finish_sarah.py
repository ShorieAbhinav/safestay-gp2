"""Run Sarah's real evidence steps and build a credential-free return package."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import config
from hotels import validate_stay
from sarah_check import check_sarah


def save_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


def saved_example():
    path = config.T4_HOTELS_FILE.parent / config.T4_PROVENANCE_NAME
    query = json.loads(path.read_text(encoding="utf-8"))["query"]
    validate_stay(query["check_in"], query["nights"], query["guests"], query["max_price_per_night"])
    return query


def bundle_evidence(root=config.ROOT, destination=None):
    root = Path(root).resolve()
    destination = Path(destination) if destination else root / config.SARAH_EVIDENCE_ARCHIVE.name
    candidates = set()
    for directory in config.SARAH_BUNDLE_DIRECTORIES:
        folder = root / directory
        if folder.is_dir():
            for path in folder.rglob("*"):
                if (path.is_file() and not path.is_symlink()
                        and path.name != ".env" and not path.name.startswith(".env.")
                        and not path.name.endswith((".pyc", ".pyo"))
                        and not any(part in config.SARAH_BUNDLE_EXCLUDED_PARTS for part in path.relative_to(root).parts)):
                    candidates.add(path)
    source_hashes = {}
    for path in [root / "app.py", *sorted((root / "src").glob("*.py"))]:
        if path.is_file():
            source_hashes[path.relative_to(root).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    manifest = {"created_at": datetime.now(timezone.utc).isoformat(),
                "purpose": "Actual execution evidence for review and merging; not the final team submission.",
                "source_sha256": source_hashes, "files": []}
    # Credentials must never leave the laptop inside an error response or log.
    secrets = [value.encode("utf-8") for name, value in os.environ.items()
               if (name.endswith("_API_KEY") or name in {"SOCRATA_APP_TOKEN", "SERPAPI_KEY"}) and len(value) >= 8]
    for path in sorted(candidates):
        raw = path.read_bytes()
        if any(secret in raw for secret in secrets):
            raise ValueError("A credential was detected in an evidence file. No return archive was created.")
        manifest["files"].append({"path": path.relative_to(root).as_posix(),
                                  "sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw)})
    temporary = destination.with_suffix(".zip.tmp")
    with zipfile.ZipFile(temporary, "w", zipfile.ZIP_DEFLATED, compresslevel=7) as archive:
        for path in sorted(candidates):
            archive.write(path, path.relative_to(root).as_posix())
        archive.writestr("evidence_manifest.json", json.dumps(manifest, indent=2) + "\n")
    with zipfile.ZipFile(temporary) as archive:
        if archive.testzip() is not None:
            raise ValueError("Return archive did not pass its integrity check.")
    temporary.replace(destination)
    return destination


def run_step(name, arguments):
    print(f"\n{name}", flush=True)
    config.SARAH_LAUNCHER_LOG.parent.mkdir(parents=True, exist_ok=True)
    with config.SARAH_LAUNCHER_LOG.open("a", encoding="utf-8") as log:
        log.write(f"\n=== {datetime.now(timezone.utc).isoformat()} {name} ===\n")
        child_env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
        process = subprocess.Popen([sys.executable, "-X", "utf8", *arguments], cwd=config.ROOT,
                                   stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                   text=True, encoding="utf-8", errors="replace", env=child_env)
        for line in process.stdout:
            print(line, end="", flush=True)
            log.write(line)
        code = process.wait()
    return {"step": name, "returncode": code, "passed": code == 0}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-only", action="store_true", help="Inspect existing evidence only; no API calls.")
    parser.add_argument("--offline", action="store_true", help="Replay only genuine cached model/source responses.")
    args = parser.parse_args()
    steps, blocked = [], None
    if not args.check_only:
        if not args.offline and not os.environ.get("GROQ_API_KEY"):
            blocked = "GROQ_API_KEY is not configured in this project's local .env. No model evidence was invented."
        else:
            try:
                query = saved_example()
                command = ["src/run_acceptance.py", "--check-in", query["check_in"],
                           "--nights", str(query["nights"]), "--guests", str(query["guests"]),
                           "--budget", str(query["max_price_per_night"])]
                if args.offline:
                    command.append("--offline")
                steps.append(run_step("Record and verify application conversations", command))
                command = ["src/refresh_summaries.py", "--months", *map(str, config.SARAH_DEFAULT_MONTHS),
                           "--budget", str(query["max_price_per_night"])]
                if args.offline:
                    command.append("--offline")
                steps.append(run_step("Generate and verify two Task 8 summaries", command))
            except (OSError, ValueError, KeyError) as exc:
                blocked = "The saved example is missing or no longer a valid future stay. Prepare a new dated hotel example first."
    # Report status is calculated before and after building, so its evidence
    # page reflects this execution and the final inventory includes the PDF.
    result = check_sarah()
    save_json(config.SARAH_CHECK_FILE, result)
    if not args.check_only and (config.ROOT / "scripts/build_sarah_report.py").is_file():
        steps.append(run_step("Update Sarah's report contribution", ["scripts/build_sarah_report.py"]))
        result = check_sarah()
        save_json(config.SARAH_CHECK_FILE, result)
    record = {"finished_at": datetime.now(timezone.utc).isoformat(),
              "scope": "Sarah's Tasks 4, 5 and 8; partner tasks and whole-team submission are not certified.",
              "blocked_reason": blocked, "steps": steps,
              "automated_checks_passed": result["automated_checks_passed"],
              "manual_review": result.get("manual_review", [])}
    save_json(config.SARAH_COMPLETION_FILE, record)
    try:
        archive = bundle_evidence()
        print(f"\nReturn package created: {archive.name}")
        print("You can share that ZIP for review. Your .env and API keys are excluded.")
    except ValueError as exc:
        print(str(exc))
        raise SystemExit(1)
    if blocked:
        print(blocked)
    print(f"Sarah automated checks passed: {result['automated_checks_passed']}")
    print("Manual disclosure, laptop map review, understanding and demo preparation still require personal confirmation.")
    raise SystemExit(0 if not blocked and all(step['passed'] for step in steps) and result['automated_checks_passed'] else 1)


if __name__ == "__main__":
    main()
