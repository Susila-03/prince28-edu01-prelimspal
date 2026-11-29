"""Generate docs/INGEST_REPORT.md from the local ingestion database."""

import asyncio
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import text

from prelimspal.config import get_settings
from prelimspal.db.session import make_engine

OUTPUT = Path("docs/INGEST_REPORT.md")
START = "<!-- generated:start -->"
END = "<!-- generated:end -->"


async def main():
    engine = make_engine(get_settings())

    try:
        async with engine.connect() as conn:
            documents = (
                (
                    await conn.execute(
                        text("""
                        SELECT doc_type, COUNT(*) AS documents
                        FROM documents
                        GROUP BY doc_type
                        ORDER BY doc_type
                    """)
                    )
                )
                .mappings()
                .all()
            )

            pages = (
                (
                    await conn.execute(
                        text("""
                        SELECT
                            COUNT(*) AS total_pages,
                            COALESCE(SUM(char_length(text)), 0) AS characters
                        FROM pages
                    """)
                    )
                )
                .mappings()
                .one()
            )

            statuses = (
                (
                    await conn.execute(
                        text("""
                        SELECT status, COUNT(*) AS files
                        FROM ingest_items
                        GROUP BY status
                        ORDER BY status
                    """)
                    )
                )
                .mappings()
                .all()
            )

            failures = (
                (
                    await conn.execute(
                        text("""
                        SELECT path, reason, detail
                        FROM parse_failures
                        ORDER BY path
                    """)
                    )
                )
                .mappings()
                .all()
            )

            dead_letters = (
                (
                    await conn.execute(
                        text("""
                        SELECT id, record->>'path' AS path,
                               attempts, error
                        FROM ingest_items
                        WHERE status = 'failed'
                        ORDER BY id
                    """)
                    )
                )
                .mappings()
                .all()
            )

        total_pages = pages["total_pages"]
        characters = pages["characters"]
        estimated_tokens = round(characters / 4)

        lines = [
            f"## Generated: {datetime.now(UTC).strftime('%Y-%m-%d %H:%M UTC')}",
            "",
            "### Documents",
            "",
            "| Document type | Count |",
            "|---|---:|",
        ]

        for row in documents:
            lines.append(f"| {row['doc_type']} | {row['documents']} |")

        lines.extend(
            [
                "",
                "### Pages and text size",
                "",
                f"- Total pages: **{total_pages}**",
                f"- Characters of extracted text: **{characters:,}**",
                f"- Estimated tokens (characters / 4): **{estimated_tokens:,}**",
                "",
                "### Ingestion status",
                "",
                "| Status | Files |",
                "|---|---:|",
            ]
        )

        for row in statuses:
            lines.append(f"| {row['status']} | {row['files']} |")

        lines.extend(
            [
                "",
                "### Parse failures",
                "",
            ]
        )

        if failures:
            for row in failures:
                lines.append(f"- `{row['path']}` — {row['reason']}: {row['detail']}")
        else:
            lines.append("None.")

        lines.extend(
            [
                "",
                "### Dead-letter items",
                "",
                f"Total failed items: **{len(dead_letters)}**",
                "",
            ]
        )

        if dead_letters:
            lines.extend(
                [
                    "| ID | Path | Attempts | Error |",
                    "|---:|---|---:|---|",
                ]
            )
            for row in dead_letters:
                error = (row["error"] or "").replace("|", "\\|")
                lines.append(f"| {row['id']} | {row['path']} | {row['attempts']} | {error} |")
        else:
            lines.append("No failed ingestion items in this database.")

        generated_content = "\n".join(lines)

        OUTPUT.parent.mkdir(parents=True, exist_ok=True)

        if OUTPUT.exists():
            existing = OUTPUT.read_text(encoding="utf-8")
            if START in existing and END in existing:
                prefix = existing.split(START, 1)[0] + START + "\n\n"
                suffix = "\n" + END + existing.split(END, 1)[1]
            else:
                prefix = "# Ingestion report\n\n" + START + "\n\n"
                suffix = "\n" + END + "\n\n## What I learnt\n\n- \n- \n- \n"
        else:
            prefix = "# Ingestion report\n\n" + START + "\n\n"
            suffix = "\n" + END + "\n\n## What I learnt\n\n- \n- \n- \n"

        OUTPUT.write_text(
            prefix + generated_content + suffix,
            encoding="utf-8",
        )

        print(
            f"documents={sum(row['documents'] for row in documents)} "
            f"pages={total_pages} dead_letter={len(dead_letters)} "
            f"-> {OUTPUT}"
        )

    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
