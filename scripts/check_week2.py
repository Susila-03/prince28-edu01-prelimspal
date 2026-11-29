from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from urllib.error import URLError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
passed = 0
failed = 0
warnings = 0


def report(status: str, message: str) -> None:
    global passed, failed, warnings

    print(f"[{status}] {message}")

    if status == "PASS":
        passed += 1
    elif status == "FAIL":
        failed += 1
    else:
        warnings += 1


def check_file(relative: str) -> bool:
    exists = (ROOT / relative).is_file()
    report("PASS" if exists else "FAIL", f"File exists: {relative}")
    return exists


def check_contains(relative: str, pattern: str, description: str) -> bool:
    path = ROOT / relative

    if not path.is_file():
        report("FAIL", f"{description}: missing {relative}")
        return False

    content = path.read_text(encoding="utf-8", errors="replace")
    found = re.search(pattern, content, re.IGNORECASE | re.MULTILINE) is not None
    report("PASS" if found else "FAIL", description)
    return found


def run_command(command: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(
        command,
        cwd=ROOT,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        errors="replace",
        check=False,
    )


def check_manifest() -> None:
    path = ROOT / "data/manifest.jsonl"

    if not path.is_file():
        report("FAIL", "Manifest file exists")
        return

    entries = []
    invalid = 0

    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue

        try:
            item = json.loads(line)
            if not isinstance(item, dict):
                raise ValueError("entry is not an object")
            entries.append(item)
        except (json.JSONDecodeError, ValueError) as exc:
            invalid += 1
            print(f"  Invalid manifest line {line_number}: {exc}")

    if invalid:
        report("FAIL", f"Manifest JSONL has {invalid} invalid line(s)")
    else:
        report("PASS", f"Manifest JSONL is valid ({len(entries)} entries)")

    downloaded = sum(1 for item in entries if item.get("status") == "downloaded")
    report(
        "PASS" if downloaded else "FAIL",
        f"Manifest has downloaded entries ({downloaded})",
    )

    missing_fields = [
        index + 1
        for index, item in enumerate(entries)
        if not item.get("url") or not item.get("path")
    ]

    report(
        "PASS" if not missing_fields else "FAIL",
        "Manifest entries contain URL and path fields"
        if not missing_fields
        else f"Manifest entries missing URL/path: {missing_fields}",
    )


def check_prompt_testset() -> None:
    path = ROOT / "eval/prompt_testset.jsonl"

    if not path.is_file():
        report("FAIL", "Prompt evaluation testset exists")
        return

    rows = []
    invalid = 0

    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue

        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            invalid += 1
            print(f"  Invalid testset JSON on line {line_number}")

    report(
        "PASS" if len(rows) == 20 and invalid == 0 else "FAIL",
        f"Prompt testset has 20 valid JSONL records ({len(rows)} found)",
    )


def check_migrations() -> None:
    migration_dir = ROOT / "migrations/versions"

    if not migration_dir.is_dir():
        report("FAIL", "Alembic migrations directory exists")
        return

    migrations = list(migration_dir.glob("*.py"))
    report(
        "PASS" if migrations else "FAIL",
        f"Alembic migration files found ({len(migrations)})",
    )

    required = {
        "parse_failures": "parse_failures",
        "llm_calls": "llm_calls",
        "ingest_jobs_and_items": "ingest_items",
    }

    all_text = "\n".join(path.read_text(encoding="utf-8", errors="replace") for path in migrations)

    for description, table in required.items():
        found = table in all_text
        report(
            "PASS" if found else "FAIL",
            f"Migration includes {description} ({table})",
        )


def check_notes() -> None:
    path = ROOT / "NOTES.md"

    if not path.is_file():
        report("FAIL", "NOTES.md exists")
        return

    notes = path.read_text(encoding="utf-8", errors="replace")

    for day in ("D06", "D07", "D08", "D09"):
        found = (
            re.search(
                rf"^## {day}\b",
                notes,
                re.IGNORECASE | re.MULTILINE,
            )
            is not None
        )
        report("PASS" if found else "FAIL", f"NOTES.md contains {day} evidence")

    prompt_markers = "<!-- prompts:start -->" in notes and "<!-- prompts:end -->" in notes
    report(
        "PASS" if prompt_markers else "FAIL",
        "NOTES.md contains both D09 prompt markers",
    )

    parser_evidence = "Real-document parser comparison" in notes
    report(
        "PASS" if parser_evidence else "FAIL",
        "NOTES.md contains real-document parser comparison",
    )


def check_unit_tests() -> None:
    print("\n--- UNIT TESTS ---")
    result = run_command(["uv", "run", "pytest", "tests/unit"])

    print(result.stdout.rstrip())

    report(
        "PASS" if result.returncode == 0 else "FAIL",
        "Unit test suite",
    )


def check_live(url: str) -> None:
    print("\n--- OPTIONAL LIVE CHECKS ---")

    base = url.rstrip("/")

    for endpoint in ("/health", "/ready"):
        target = base + endpoint

        try:
            request = Request(
                target,
                headers={"User-Agent": "PrelimsPal-Week2-SelfCheck/1.0"},
            )
            with urlopen(request, timeout=15) as response:
                ok = 200 <= response.status < 300
                report(
                    "PASS" if ok else "FAIL",
                    f"GET {endpoint} returned HTTP {response.status}",
                )
        except (URLError, TimeoutError, OSError) as exc:
            report("FAIL", f"GET {endpoint} failed: {exc}")


def main() -> int:
    parser = argparse.ArgumentParser(description="PrelimsPal Week 2 repository self-check")
    parser.add_argument(
        "--skip-tests",
        action="store_true",
        help="Skip running the unit test suite",
    )
    parser.add_argument(
        "--url",
        help="Optional deployed base URL for /health and /ready checks",
    )
    args = parser.parse_args()

    print("PrelimsPal Week 2 Self-Check")
    print(f"Repository: {ROOT}")
    print("=" * 60)

    print("\n--- D06: DOWNLOAD AND DATASET ---")
    for file in (
        "src/prelimspal/ingest/fetch.py",
        "scripts/fetch.py",
        "DATASET.md",
        "docs/CAPACITY.md",
    ):
        check_file(file)
    check_manifest()

    print("\n--- D07: PARSING ---")
    for file in (
        "src/prelimspal/ingest/parse.py",
        "src/prelimspal/ingest/store.py",
        "scripts/parse_corpus.py",
        "scripts/compare_parsers.py",
    ):
        check_file(file)
    check_migrations()

    print("\n--- D08: LLM GATEWAY ---")
    for file in (
        "src/prelimspal/llm/gateway.py",
        "src/prelimspal/api/routes/chat.py",
        "src/prelimspal/api/routes/health.py",
        "prompts/chat_system_v1.md",
        ".env.example",
        "Dockerfile",
    ):
        check_file(file)

    check_contains(
        ".env.example",
        r"^GEMINI_API_KEY=your_gemini_api_key_here$",
        "Example Gemini key uses a placeholder",
    )
    check_contains(
        ".env.example",
        r"^GROQ_API_KEY=your_groq_api_key_here$",
        "Example Groq key uses a placeholder",
    )

    print("\n--- D09: PROMPTS AND EVALUATION ---")
    for file in (
        "src/prelimspal/llm/prompts.py",
        "src/prelimspal/llm/classify.py",
        "src/prelimspal/llm/doc_meta.py",
        "src/prelimspal/llm/extract.py",
        "prompts/classify_v1.md",
        "prompts/classify_v2.md",
        "prompts/classify_v3.md",
        "prompts/classify_v4.md",
        "prompts/extract_v1.md",
        "eval/prompt_testset.jsonl",
    ):
        check_file(file)
    check_prompt_testset()
    check_notes()

    print("\n--- D10: QUEUE AND INGESTION ---")
    for file in (
        "src/prelimspal/workers/queue.py",
        "src/prelimspal/workers/ingest.py",
        "src/prelimspal/workers/main.py",
        "src/prelimspal/db/ingest_jobs.py",
        "src/prelimspal/api/routes/ingest.py",
        "docs/INGEST_REPORT.md",
        "docker-compose.yml",
    ):
        check_file(file)

    check_contains(
        "docker-compose.yml",
        r"arq.*prelimspal\.workers\.main\.WorkerSettings",
        "Docker Compose defines the ARQ worker command",
    )
    check_contains(
        "docs/INGEST_REPORT.md",
        r"<!-- generated:start -->",
        "Ingestion report has generated start marker",
    )
    check_contains(
        "docs/INGEST_REPORT.md",
        r"<!-- generated:end -->",
        "Ingestion report has generated end marker",
    )

    tag_result = run_command(["git", "tag", "--list", "week-2"])
    tag_exists = "week-2" in tag_result.stdout.splitlines()
    report("PASS" if tag_exists else "FAIL", "Git tag week-2 exists")

    print("\n--- PROJECT CONFIGURATION ---")
    for file in (
        "pyproject.toml",
        "alembic.ini",
        "README.md",
        "eval/prompt_testset.jsonl",
    ):
        check_file(file)

    check_contains(
        "README.md",
        r"https://prelimspal-new\.onrender\.com",
        "README references the current production service",
    )

    if not args.skip_tests:
        check_unit_tests()

    if args.url:
        check_live(args.url)

    print("\n" + "=" * 60)
    print(f"RESULT: {passed} passed, {failed} failed, {warnings} warnings")

    if failed:
        print("SELF-CHECK FAILED: review the failed checks above.")
        return 1

    print("SELF-CHECK PASSED.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
