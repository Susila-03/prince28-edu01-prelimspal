"""The ingest job against a real Postgres: done, skipped, failed, retried, never lost or doubled."""

from pathlib import Path
from typing import Literal

import pytest
from arq import Retry
from pydantic import BaseModel
from sqlalchemy import func, select

from prelimspal.config import Settings
from prelimspal.db.ingest_jobs import IngestRepository
from prelimspal.db.models import (
    Chunk,
    Document,
    EmbeddingCache,
    IngestItem,
    IngestJob,
    ParseFailure,
)
from prelimspal.db.session import make_engine, make_sessionmaker
from prelimspal.ingest.embed import EmbeddingError, FakeEmbedder
from prelimspal.llm.gateway import FakeLLM, LLMError, LLMGateway
from prelimspal.workers.ingest import Pace, ingest_document

GOOD = '{"kind": "circular", "topics": ["fees"]}'


class Notice(BaseModel):
    kind: Literal["circular", "guideline"]
    topics: list[str]


async def no_sleep(seconds: float) -> None:
    pass


@pytest.fixture
async def world(database_url, tmp_path):
    """A clean database, files on disk, and everything a job finds in its ctx."""
    settings = Settings(
        app_env="ci",
        database_url=database_url,
        _env_file=None,
    )
    engine = make_engine(settings)
    sessionmaker = make_sessionmaker(engine)

    async with sessionmaker() as session:
        for table in (Document, ParseFailure, IngestJob):
            await session.execute(table.__table__.delete())
        await session.commit()

    (tmp_path / "fees.md").write_text(
        "# Fee rules\n\nFees change in 2024.",
        encoding="utf-8",
    )
    (tmp_path / "broken.pdf").write_bytes(b"this is not a pdf")

    def record(name: str, **changes) -> dict:
        base = {
            "url": f"https://x.test/{name}",
            "source": "x",
            "licence": "CC BY 4.0",
            "via": "http",
            "path": str(tmp_path / name),
            "sha256": "0" * 64,
            "status": "downloaded",
        }
        return base | changes

    llm = FakeLLM()

    ctx = {
        "settings": settings,
        "sessionmaker": sessionmaker,
        "http": None,
        "pace": Pace(6000, sleep=no_sleep),
        "gateway": LLMGateway([llm], sleep=no_sleep),
        "extract": {
            "schema": Notice,
            "prompt": "Fill.",
            "version": "extract_v1",
            "chars": 2000,
        },
    }

    async def queue(*records: dict) -> tuple[str, list[int]]:
        async with sessionmaker() as session:
            return await IngestRepository(session).create(list(records))

    async def item(item_id: int) -> IngestItem:
        async with sessionmaker() as session:
            return await session.get(IngestItem, item_id)

    async def count(table) -> int:
        async with sessionmaker() as session:
            return await session.scalar(select(func.count()).select_from(table))

    yield {
        "ctx": ctx,
        "llm": llm,
        "record": record,
        "queue": queue,
        "item": item,
        "count": count,
    }

    await engine.dispose()


async def test_a_document_is_ingested_once_however_often_its_job_runs(world):
    ctx, llm = world["ctx"], world["llm"]

    job_id, (first,) = await world["queue"](world["record"]("fees.md"))
    llm.script = [GOOD]

    assert await ingest_document(ctx, first) == "done"

    done = await world["item"](first)
    assert (done.status, done.attempts, done.pages, done.error) == (
        "done",
        1,
        1,
        "",
    )
    assert await ingest_document(ctx, first) == "ignored"

    _, (again,) = await world["queue"](world["record"]("fees.md"))
    assert await ingest_document(ctx, again) == "skipped"
    assert await world["count"](Document) == 1
    assert llm.calls == 1

    async with ctx["sessionmaker"]() as session:
        document = await session.scalar(select(Document))
        progress = await IngestRepository(session).progress(job_id)

    assert document.metadata_["kind"] == "circular"
    assert document.title == "Fee rules"
    assert progress["status"] == "finished"
    assert progress["counts"]["done"] == 1
    assert progress["pages"] == 1
    assert progress["dead_letter"] == []


async def test_a_poison_message_goes_to_the_dead_letter_list_without_retries(world):
    ctx = world["ctx"]

    by_hand = world["record"](
        "not-on-this-machine.pdf",
        via="manual",
    )
    job_id, (broken, missing) = await world["queue"](
        world["record"]("broken.pdf"),
        by_hand,
    )

    assert await ingest_document(ctx, broken) == "failed"
    assert await ingest_document(ctx, missing) == "failed"

    assert (await world["item"](broken)).error.startswith("parse: ")
    assert "by hand" in (await world["item"](missing)).error
    assert await world["count"](ParseFailure) == 1
    assert await world["count"](Document) == 0

    async with ctx["sessionmaker"]() as session:
        repo = IngestRepository(session)
        progress = await repo.progress(job_id)

        assert progress["status"] == "finished"
        assert progress["counts"]["failed"] == 2
        assert {entry["attempts"] for entry in progress["dead_letter"]} == {1}
        assert len(await repo.known_ids()) == 1
        assert len(await repo.failed_records()) == 2


async def test_a_temporary_failure_is_retried_and_only_then_given_up(world):
    ctx, llm = world["ctx"], world["llm"]

    _, (item_id,) = await world["queue"](world["record"]("fees.md"))
    llm.script = [LLMError("HTTP 429: slow down", retryable=False)] * 3

    with pytest.raises(Retry):
        await ingest_document(ctx, item_id)

    waiting = await world["item"](item_id)
    assert (waiting.status, waiting.attempts) == ("queued", 1)
    assert "429" in waiting.error
    assert await world["count"](Document) == 1

    async with ctx["sessionmaker"]() as session:
        assert await IngestRepository(session).open_item_ids() == [item_id]

    with pytest.raises(Retry):
        await ingest_document(ctx, item_id)

    assert await ingest_document(ctx, item_id) == "failed"
    assert "gave up after 3 tries" in (await world["item"](item_id)).error

    _, (later,) = await world["queue"](world["record"]("fees.md"))
    llm.script = [GOOD]
    ctx["gateway"] = LLMGateway([llm], sleep=no_sleep)

    assert await ingest_document(ctx, later) == "done"
    assert await world["count"](Document) == 1


async def test_a_document_that_keeps_killing_the_worker_is_given_up(world):
    ctx = world["ctx"]

    _, (item_id,) = await world["queue"](world["record"]("fees.md"))

    async with ctx["sessionmaker"]() as session:
        item = await session.get(IngestItem, item_id)
        item.status, item.attempts = "running", 3
        await session.commit()

    assert await ingest_document(ctx, item_id) == "failed"
    assert "never finished" in (await world["item"](item_id)).error
    assert await world["count"](Document) == 0


async def test_the_job_cuts_chunks_even_when_extraction_fails_and_updates_them_later(
    world,
):
    ctx, llm = world["ctx"], world["llm"]

    _, (first,) = await world["queue"](world["record"]("fees.md"))

    llm.script = ["not json"] * 3
    assert await ingest_document(ctx, first) == "failed"
    assert (await world["item"](first)).error.startswith("extract: ")

    chunks = await world["count"](Chunk)
    assert chunks >= 1  # No record, but the text can still be searched.

    _, (again,) = await world["queue"](world["record"]("fees.md"))
    llm.script = [GOOD]

    assert await ingest_document(ctx, again) == "done"

    async with ctx["sessionmaker"]() as session:
        chunk = await session.scalar(select(Chunk))

    assert chunk.metadata_["kind"] == "circular"
    assert chunk.page_no == 1
    assert await world["count"](Chunk) == chunks


async def test_the_job_embeds_new_chunks_once_and_retries_when_the_provider_is_busy(
    world,
):
    ctx = world["ctx"]
    llm = world["llm"]

    embedder = FakeEmbedder()
    ctx["embedder"] = embedder
    ctx["embed_pace"] = None

    # First ingestion: create chunks and cache embeddings.
    _, (first,) = await world["queue"](world["record"]("fees.md"))
    llm.script = [GOOD]

    assert await ingest_document(ctx, first) == "done"

    first_calls = embedder.calls
    assert first_calls >= 1

    async with ctx["sessionmaker"]() as session:
        chunk_hashes = select(Chunk.sha256).where(Chunk.kind != "parent").distinct()

        expected = await session.scalar(select(func.count()).select_from(chunk_hashes.subquery()))

        cached_after_first = await session.scalar(
            select(func.count())
            .select_from(EmbeddingCache)
            .where(
                EmbeddingCache.model == embedder.model,
                EmbeddingCache.dims == embedder.dims,
                EmbeddingCache.sha256.in_(chunk_hashes),
            )
        )

    assert expected > 0
    assert cached_after_first == expected

    # Second ingestion: cached embeddings prevent another embed call.
    _, (second,) = await world["queue"](world["record"]("fees.md"))

    assert await ingest_document(ctx, second) == "skipped"
    assert embedder.calls == first_calls

    async with ctx["sessionmaker"]() as session:
        chunk_hashes = select(Chunk.sha256).where(Chunk.kind != "parent").distinct()

        cached_after_second = await session.scalar(
            select(func.count())
            .select_from(EmbeddingCache)
            .where(
                EmbeddingCache.model == embedder.model,
                EmbeddingCache.dims == embedder.dims,
                EmbeddingCache.sha256.in_(chunk_hashes),
            )
        )

    assert cached_after_second == cached_after_first

    # Third ingestion: simulate a provider quota error.
    class Busy(FakeEmbedder):
        async def embed(self, texts: list[str], *, query: bool = False):
            raise EmbeddingError("HTTP 429: quota", 429)

    busy_path = Path(world["record"]("fees.md")["path"]).with_name("busy-fees.md")

    busy_path.write_text(
        "# New fee rules\n\nA new fee applies in 2025.",
        encoding="utf-8",
    )

    busy_record = world["record"](
        "busy-fees.md",
        path=str(busy_path),
    )

    ctx["embedder"] = Busy()
    llm.script = [GOOD]

    _, (third,) = await world["queue"](busy_record)

    with pytest.raises(Retry):
        await ingest_document(ctx, third)

    waiting = await world["item"](third)
    assert waiting.status == "queued"
    assert "429" in waiting.error
