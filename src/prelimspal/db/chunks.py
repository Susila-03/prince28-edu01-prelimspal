"""All SQL for the chunks table."""

import random
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from prelimspal.db.models import Chunk, Document, Page
from prelimspal.ingest.chunk import Pages, Piece

# Bookkeeping keys of documents.metadata that search filters do not need.
SKIP_KEYS = {"extract", "parser", "pages", "tables", "chars", "summary"}
BUCKETS = (0, 50, 100, 200, 300, 400, 600, 1000)


def chunk_metadata(document: Document) -> dict[str, Any]:
    """Copy searchable document metadata without ingestion bookkeeping."""
    kept = {
        key: value
        for key, value in (document.metadata_ or {}).items()
        if key not in SKIP_KEYS and value not in (None, "", [])
    }
    return {**kept, "doc_type": document.doc_type}


def percentile(values: list[int], q: float) -> int:
    """Return the value at percentile q using the nearest indexed value."""
    if not 0 <= q <= 1:
        raise ValueError("q must be between 0 and 1")
    return values[min(len(values) - 1, int(q * len(values)))] if values else 0


class ChunkRepository:
    """Read, replace and report document chunks."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def pages(self, document_id: int) -> Pages:
        """Return the document's pages in page-number order."""
        result = await self.session.execute(
            select(Page.page_no, Page.text, Page.headings)
            .where(Page.document_id == document_id)
            .order_by(Page.page_no)
        )
        return [(page_no, text, list(headings or [])) for page_no, text, headings in result]

    async def exists(self, document_id: int, strategy: str) -> bool:
        """Check whether chunks already exist for this document and strategy."""
        stmt = (
            select(Chunk.id)
            .where(
                Chunk.document_id == document_id,
                Chunk.strategy == strategy,
            )
            .limit(1)
        )
        return await self.session.scalar(stmt) is not None

    async def todo(
        self,
        strategy: str,
        *,
        rebuild: bool = False,
    ) -> list[Document]:
        """Return parsed, non-record documents that need chunking."""
        has_pages = select(Page.id).where(Page.document_id == Document.id).exists()

        stmt = (
            select(Document)
            .where(
                Document.doc_type != "record",
                has_pages,
            )
            .order_by(Document.id)
        )

        if not rebuild:
            done = select(Chunk.document_id).where(Chunk.strategy == strategy)
            stmt = stmt.where(Document.id.not_in(done))

        return list(await self.session.scalars(stmt))

    async def replace(
        self,
        document: Document,
        strategy: str,
        pieces: list[Piece],
        *,
        commit: bool = True,
    ) -> int:
        """Replace a document's chunks for one strategy."""
        try:
            await self.session.execute(
                delete(Chunk).where(
                    Chunk.document_id == document.id,
                    Chunk.strategy == strategy,
                )
            )

            metadata = chunk_metadata(document)

            rows = {
                piece.ordinal: Chunk(
                    document_id=document.id,
                    strategy=strategy,
                    ordinal=piece.ordinal,
                    kind=piece.kind,
                    page_no=piece.page_no,
                    page_end=piece.page_end,
                    headings=list(piece.headings),
                    metadata_=metadata,
                    tokens=piece.tokens,
                    sha256=piece.sha256,
                    text=piece.text,
                )
                for piece in pieces
            }

            # Insert parents first so their database IDs are available.
            parents = [rows[piece.ordinal] for piece in pieces if piece.kind == "parent"]
            self.session.add_all(parents)
            await self.session.flush()

            # Connect children to their parent database IDs.
            children = []
            for piece in pieces:
                if piece.kind == "parent":
                    continue

                row = rows[piece.ordinal]

                if piece.parent is not None:
                    if piece.parent not in rows:
                        raise ValueError(
                            f"Missing parent ordinal {piece.parent} for piece {piece.ordinal}"
                        )
                    row.parent_id = rows[piece.parent].id

                children.append(row)

            self.session.add_all(children)

            if commit:
                await self.session.commit()
            else:
                await self.session.flush()

            return len(children)

        except Exception:
            await self.session.rollback()
            raise

    async def refresh_metadata(self, document: Document) -> None:
        """Refresh copied metadata on all existing chunks for this document."""
        chunks = await self.session.scalars(select(Chunk).where(Chunk.document_id == document.id))

        metadata = chunk_metadata(document)

        for chunk in chunks:
            chunk.metadata_ = metadata

        await self.session.commit()

    async def stats(
        self,
        strategy: str,
        limit_tokens: int,
    ) -> dict[str, Any]:
        """Calculate chunk sizes, kinds, duplicates and histogram."""
        rows = (
            await self.session.execute(
                select(Chunk.kind, Chunk.tokens, Chunk.sha256).where(Chunk.strategy == strategy)
            )
        ).all()

        sizes = sorted(tokens for kind, tokens, _ in rows if kind != "parent")
        hashes = [sha for kind, _, sha in rows if kind != "parent"]

        kinds: dict[str, int] = {}
        for kind, _, _ in rows:
            kinds[kind] = kinds.get(kind, 0) + 1

        edges = [*BUCKETS, 10**9]
        histogram = [
            sum(low <= size < high for size in sizes)
            for low, high in zip(edges, edges[1:], strict=False)
        ]

        documents = await self.session.scalar(
            select(func.count(func.distinct(Chunk.document_id))).where(Chunk.strategy == strategy)
        )

        biggest = (
            await self.session.execute(
                select(Document.title, func.count())
                .join(Chunk, Chunk.document_id == Document.id)
                .where(
                    Chunk.strategy == strategy,
                    Chunk.kind != "parent",
                )
                .group_by(Document.id)
                .order_by(func.count().desc())
                .limit(1)
            )
        ).first()

        return {
            "strategy": strategy,
            "documents": documents or 0,
            "biggest": (
                f"{biggest[0][:40]} ({biggest[1] * 100 // len(sizes)}%)"
                if biggest and sizes
                else ""
            ),
            "chunks": len(sizes),
            "parents": kinds.pop("parent", 0),
            "kinds": kinds,
            "tokens": sum(sizes),
            "min": sizes[0] if sizes else 0,
            "p10": percentile(sizes, 0.10),
            "median": percentile(sizes, 0.50),
            "p90": percentile(sizes, 0.90),
            "max": sizes[-1] if sizes else 0,
            "tiny": sum(size < 20 for size in sizes),
            "over": sum(size > limit_tokens for size in sizes),
            "duplicates": len(hashes) - len(set(hashes)),
            "histogram": histogram,
        }

    async def sample(
        self,
        strategy: str,
        count: int,
        seed: int,
    ) -> list[dict[str, Any]]:
        """Return a deterministic random sample of non-parent chunks."""
        if count < 0:
            raise ValueError("count cannot be negative")

        ids = list(
            await self.session.scalars(
                select(Chunk.id)
                .where(
                    Chunk.strategy == strategy,
                    Chunk.kind != "parent",
                )
                .order_by(Chunk.id)
            )
        )

        chosen = random.Random(seed).sample(
            ids,
            min(count, len(ids)),
        )

        if not chosen:
            return []

        result = await self.session.execute(
            select(Chunk, Document.title)
            .join(Document, Document.id == Chunk.document_id)
            .where(Chunk.id.in_(chosen))
            .order_by(Chunk.id)
        )

        return [
            {
                "id": chunk.id,
                "document": title,
                "page": chunk.page_no,
                "headings": chunk.headings,
                "kind": chunk.kind,
                "tokens": chunk.tokens,
                "text": chunk.text,
            }
            for chunk, title in result
        ]

    async def search(
        self,
        query: str,
        strategy: str,
        limit: int = 5,
    ) -> list[dict[str, Any]]:
        """Find the most relevant non-parent chunks using PostgreSQL full-text search."""
        query = query.strip()
        if not query:
            return []

        tsquery = func.plainto_tsquery("english", query)
        vector = func.to_tsvector("english", Chunk.text)
        rank = func.ts_rank_cd(vector, tsquery)

        stmt = (
            select(
                Chunk.id,
                Chunk.document_id,
                Document.title,
                Document.source_url,
                Chunk.page_no,
                Chunk.page_end,
                Chunk.headings,
                Chunk.text,
                rank.label("rank"),
            )
            .join(Document, Document.id == Chunk.document_id)
            .where(
                Chunk.strategy == strategy,
                Chunk.kind != "parent",
                vector.op("@@")(tsquery),
            )
            .order_by(rank.desc(), Chunk.document_id, Chunk.page_no)
            .limit(max(1, min(limit, 20)))
        )

        rows = await self.session.execute(stmt)
        return [dict(row._mapping) for row in rows]
