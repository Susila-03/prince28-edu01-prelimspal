"""POST /v1/chat (streaming) and GET /v1/usage."""

import json
from collections.abc import AsyncIterator
from dataclasses import asdict
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from prelimspal.api.deps import ChunkRepoDep, GatewayDep, UsageDep
from prelimspal.llm.gateway import LLMResult, LLMUnavailable

router = APIRouter(tags=["chat"])

PROMPT_VERSION = "chat_system_v1"


def load_prompt(directory: Path, name: str = PROMPT_VERSION) -> str:
    """Read a prompt file. Fail fast if it is missing."""
    return (directory / f"{name}.md").read_text(encoding="utf-8").strip()


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    stream: bool = True


def sse(data: dict, event: str = "") -> str:
    """Format one server-sent event."""
    head = f"event: {event}\n" if event else ""
    return f"{head}data: {json.dumps(data, ensure_ascii=False)}\n\n"


def summary(result: LLMResult) -> dict:
    return {k: v for k, v in asdict(result).items() if k != "text"}


def make_citations(rows: list[dict]) -> list[dict]:
    """Build source citations from retrieved database chunks."""
    return [
        {
            "title": row["title"],
            "source_url": row["source_url"],
            "page_start": row["page_no"],
            "page_end": row["page_end"],
            "headings": row["headings"] or [],
        }
        for row in rows
    ]


def retrieval_context(rows: list[dict]) -> str:
    """Format retrieved passages and their citation labels for the model."""
    if not rows:
        return (
            "No supporting passages were found in the indexed documents. "
            "Do not answer from general knowledge. Say: "
            "'I don't know based on the currently indexed documents.'"
        )

    passages = []
    for index, row in enumerate(rows, start=1):
        page = str(row["page_no"])
        if row["page_end"] and row["page_end"] != row["page_no"]:
            page += f"-{row['page_end']}"
        headings = " > ".join(row["headings"] or [])
        passages.append(
            f"[Source {index}: {row['title']}, page {page}]\nSection: {headings}\n{row['text']}"
        )

    return "\n\n".join(passages)


@router.post("/chat")
async def chat(
    body: ChatRequest,
    request: Request,
    gateway: GatewayDep,
    chunks: ChunkRepoDep,
):
    settings = request.app.state.settings
    rows = await chunks.search(
        body.message,
        strategy=settings.chunk_strategy,
        limit=5,
    )
    citations = make_citations(rows)

    system_prompt = (
        request.app.state.system_prompt
        + "\n\nRETRIEVAL RULES:\n"
        + "- Answer UPSC questions only from the retrieved passages below.\n"
        + "- Do not invent facts, sources, or page numbers.\n"
        + "- Cite supporting claims using [Source 1, page N] labels.\n"
        + "- If the passages do not support an answer, say: "
        "'I don't know based on the currently indexed documents.'\n\n"
        + "RETRIEVED PASSAGES:\n"
        + retrieval_context(rows)
    )
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": body.message},
    ]

    try:
        if not body.stream:
            result = await gateway.generate(messages, prompt_version=PROMPT_VERSION)
            return {
                "answer": result.text,
                "citations": citations,
                **summary(result),
            }

        stream = gateway.stream(messages, prompt_version=PROMPT_VERSION)
        first = await anext(stream)
    except LLMUnavailable as exc:
        raise HTTPException(
            status_code=503,
            detail=f"No model could answer: {exc}",
        ) from exc

    async def events() -> AsyncIterator[str]:
        yield sse({"citations": citations}, event="sources")
        item: str | LLMResult = first
        try:
            while True:
                if isinstance(item, LLMResult):
                    yield sse(
                        {**summary(item), "citations": citations},
                        event="done",
                    )
                    return
                yield sse({"delta": item})
                item = await anext(stream)
        except LLMUnavailable as exc:
            yield sse({"detail": str(exc)}, event="error")

    headers = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
    return StreamingResponse(events(), media_type="text/event-stream", headers=headers)


@router.get("/usage")
async def usage(repo: UsageDep, days: Annotated[int, Query(ge=1, le=90)] = 7) -> dict:
    """Tokens and rupees per day, from the llm_calls table."""
    rows = await repo.by_day(days)
    total = round(sum(row["cost_inr"] for row in rows), 4)
    return {"days": rows, "total_cost_inr": total, "calls": sum(row["calls"] for row in rows)}
