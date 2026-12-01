"""Your questions, each with the place where its answer is: the yardstick for retrieval."""

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class Case:
    q: str
    expect: list[dict[str, Any]] = field(default_factory=list)

    @property
    def question(self) -> str:
        """Backward-compatible question property."""
        return self.q

    @property
    def answerable(self) -> bool:
        return bool(self.expect)


def load_cases(path: str | Path) -> list[Case]:
    """Load completed JSONL cases, skipping blank and TODO lines."""
    path = Path(path)
    cases = []

    for number, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), start=1):
        if not line.strip():
            continue

        try:
            row = json.loads(line)
            question = row["q"].strip()
        except (json.JSONDecodeError, KeyError, AttributeError) as exc:
            raise ValueError(f"{path} line {number}: not a JSON object with a 'q'") from exc

        if not isinstance(question, str) or not question:
            raise ValueError(f"{path} line {number}: question must be non-empty")

        if "TODO" in json.dumps(row):
            continue

        expect = row.get("expect", [])
        if not isinstance(expect, list):
            raise ValueError(f"{path} line {number}: 'expect' must be a list")

        cases.append(Case(question, expect))

    return cases


def matches(expect: dict[str, Any], row: dict[str, Any]) -> bool:
    """Does this result come from the expected document and optional page?"""
    if not isinstance(expect, dict) or not isinstance(row, dict):
        return False

    wanted = str(expect.get("doc", "")).casefold().strip()
    place = " ".join(str(row.get(key) or "") for key in ("document", "url", "path")).casefold()

    if not wanted or wanted not in place:
        return False

    page = expect.get("page")
    if page is None:
        return True

    try:
        expected_page = int(page)
        start = int(row["page_no"])
        end = int(row.get("page_end", start))
    except (KeyError, TypeError, ValueError):
        return False

    return start <= expected_page <= end


def first_hit(case: Case, rows: list[dict[str, Any]]) -> int | None:
    """Return the 1-based rank of the first matching result."""
    for rank, row in enumerate(rows, start=1):
        if any(matches(expected, row) for expected in case.expect):
            return rank

    return None


def summarise(ranks: list[int | None], k: int = 5) -> dict[str, float]:
    """Calculate hit@k and mean reciprocal rank."""
    if not ranks:
        return {"hit": 0.0, "mrr": 0.0}

    hit = sum(rank is not None and rank <= k for rank in ranks) / len(ranks)

    mrr = sum(1 / rank for rank in ranks if rank is not None and rank > 0) / len(ranks)

    return {
        "hit": round(hit, 3),
        "mrr": round(mrr, 3),
    }
