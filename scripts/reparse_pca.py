"""Reparse the PCA workbook and rebuild both chunk strategies atomically."""

import asyncio
import hashlib
import json
from pathlib import Path

from sqlalchemy import delete, func, select

from prelimspal.config import get_settings
from prelimspal.db.chunks import ChunkRepository
from prelimspal.db.models import Document, Page
from prelimspal.db.session import make_engine, make_sessionmaker
from prelimspal.ingest.chunk import STRATEGIES, chunk_pages
from prelimspal.ingest.parse import parse_file
from prelimspal.ingest.store import document_id

MANIFEST = Path("data/manifest.jsonl")
TARGET = "data/raw/ogd_census/PCA0000_2011_MDDS.xls"
EXPECTED_SHA = (
    "27c582ceaab6b45b77ab0ec7f40a012bc550a03c5ce5899c52c3f066e0f08108"  # pragma: allowlist secret
)


async def main() -> None:
    settings = get_settings()
    path = Path(TARGET)

    if not path.is_file():
        raise FileNotFoundError(path)

    actual_sha = hashlib.sha256(path.read_bytes()).hexdigest()
    if actual_sha != EXPECTED_SHA:
        raise ValueError("PCA workbook SHA-256 does not match the manifest")

    records = [
        json.loads(line)
        for line in MANIFEST.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    matches = [
        record
        for record in records
        if record.get("path") == TARGET and record.get("sha256") == EXPECTED_SHA
    ]
    if len(matches) != 1:
        raise ValueError(f"Expected exactly one PCA manifest record; found {len(matches)}")

    parsed = parse_file(path)
    if parsed.kind != "data" or not parsed.pages:
        raise ValueError("PCA parser returned an unexpected or empty result")

    engine = make_engine(settings)
    try:
        async with make_sessionmaker(engine)() as session:
            try:
                stmt = select(Document).where(Document.external_id == document_id(EXPECTED_SHA))
                document = await session.scalar(stmt)

                if document is None:
                    raise ValueError("Existing PCA document was not found")
                if document.doc_type == "record":
                    raise ValueError("Refusing to replace a record document")

                old_page_count = await session.scalar(
                    select(func.count()).select_from(Page).where(Page.document_id == document.id)
                )

                await session.execute(delete(Page).where(Page.document_id == document.id))
                await session.flush()

                session.add_all(
                    [
                        Page(
                            document_id=document.id,
                            page_no=page.page_no,
                            text=page.text,
                            headings=page.headings,
                        )
                        for page in parsed.pages
                    ]
                )
                await session.flush()

                metadata = dict(document.metadata_ or {})
                metadata.update(
                    {
                        "parser": parsed.parser,
                        "pages": len(parsed.pages),
                        "tables": sum(page.tables for page in parsed.pages),
                        "chars": sum(len(page.text) for page in parsed.pages),
                    }
                )
                document.metadata_ = metadata
                await session.flush()

                repo = ChunkRepository(session)
                counts = {}

                for strategy in sorted(STRATEGIES):
                    pieces = chunk_pages(
                        await repo.pages(document.id),
                        strategy,
                        settings.chunk_tokens,
                        settings.chunk_overlap,
                    )
                    counts[strategy] = await repo.replace(
                        document,
                        strategy,
                        pieces,
                        commit=False,
                    )

                await session.commit()

                print(f"Document ID: {document.id}")
                print(f"Old pages: {old_page_count}")
                print(f"New pages: {len(parsed.pages)}")
                print(f"Parser: {parsed.parser}")
                for strategy, count in counts.items():
                    print(f"New {strategy} chunks: {count}")
                print("PCA pages and both chunk strategies updated successfully.")

            except Exception:
                await session.rollback()
                raise
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
