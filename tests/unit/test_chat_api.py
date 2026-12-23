"""/v1/chat and /v1/usage, with the fake model from tests/conftest.py."""

import json

from prelimspal.api.deps import (
    get_chunk_repo,
    # keep the other existing imports
)
from prelimspal.llm.gateway import LLMError


def events(body: str) -> list[tuple[str, dict]]:
    """Parse a server-sent-event body into (event name, data) pairs."""
    out = []
    for block in body.strip().split("\n\n"):
        name = ""
        for line in block.splitlines():
            if line.startswith("event:"):
                name = line[6:].strip()
            elif line.startswith("data:"):
                out.append((name, json.loads(line[5:])))
    return out


def test_chat_without_streaming_returns_json(client, llm):
    llm.script = ["Use curly braces in the path."]
    r = client.post(
        "/v1/chat", json={"message": "How do I declare a path parameter?", "stream": False}
    )
    assert r.status_code == 200
    body = r.json()
    assert body["answer"] == "Use curly braces in the path."
    assert body["provider"] == "fake" and body["tokens_out"] == 6 and "cost_inr" in body


def test_chat_streams_pieces_and_ends_with_a_done_event(client, llm):
    llm.script = ["Use curly braces in the path."]
    r = client.post("/v1/chat", json={"message": "How do I declare a path parameter?"})
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
    received = events(r.text)
    text = "".join(data["delta"] for name, data in received if name == "")
    assert text.strip() == "Use curly braces in the path."
    assert received[-1][0] == "done" and received[-1][1]["model"] == "fake-1"


def test_supported_question_returns_retrieved_source_citation(client, llm):
    passage = {
        "title": "Sample NCERT chapter",
        "source_url": "https://example.org/sample.pdf",
        "page_no": 12,
        "page_end": 12,
        "headings": ["Chapter 2", "Fundamental Rights"],
        "text": "Fundamental Rights protect individual freedoms.",
        "rank": 0.75,
    }

    class StubChunkRepo:
        async def search(self, query, strategy, limit=5):
            assert query == "What do Fundamental Rights protect?"
            assert strategy == "structure"
            return [passage]

    client.app.dependency_overrides[get_chunk_repo] = lambda: StubChunkRepo()
    llm.script = ["Fundamental Rights protect individual freedoms. [Source 1, page 12]"]

    response = client.post(
        "/v1/chat",
        json={"message": "What do Fundamental Rights protect?", "stream": False},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["answer"] == "Fundamental Rights protect individual freedoms. [Source 1, page 12]"
    assert body["citations"] == [
        {
            "title": "Sample NCERT chapter",
            "source_url": "https://example.org/sample.pdf",
            "page_start": 12,
            "page_end": 12,
            "headings": ["Chapter 2", "Fundamental Rights"],
        }
    ]

    sent_messages = llm.seen[0]["messages"]
    system_message = sent_messages[0]["content"]
    assert "Fundamental Rights protect individual freedoms." in system_message
    assert "[Source 1: Sample NCERT chapter, page 12]" in system_message


def test_unsupported_question_gets_no_citations_and_no_evidence_instruction(client, llm):
    llm.script = ["I don't know based on the currently indexed documents."]

    response = client.post(
        "/v1/chat",
        json={"message": "What is the population of Mars?", "stream": False},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["answer"] == "I don't know based on the currently indexed documents."
    assert body["citations"] == []

    system_message = llm.seen[0]["messages"][0]["content"]
    assert "No supporting passages were found" in system_message
    assert "Do not answer from general knowledge" in system_message
    assert "I don't know based on the currently indexed documents." in system_message


def test_the_model_gets_the_system_prompt_from_the_prompt_file(client):
    assert "not sure" in client.app.state.system_prompt


def test_an_empty_message_is_a_422_problem(client):
    r = client.post("/v1/chat", json={"message": ""})
    assert r.status_code == 422 and r.headers["content-type"] == "application/problem+json"


def test_when_no_model_can_answer_the_api_says_503_not_200(client, llm):
    llm.script = [LLMError("HTTP 401: invalid API key", retryable=False)]
    r = client.post("/v1/chat", json={"message": "hello"})
    assert r.status_code == 503 and "No model could answer" in r.json()["detail"]


def test_a_failure_in_the_middle_of_a_stream_is_reported_as_an_error_event(client, llm):
    llm.script = [("partial", LLMError("HTTP 503: overloaded", retryable=True))]
    r = client.post("/v1/chat", json={"message": "hello"})
    assert r.status_code == 200
    assert events(r.text)[-1][0] == "error"


def test_usage_reports_tokens_and_rupees_per_day(client):
    r = client.get("/v1/usage")
    assert r.status_code == 200
    body = r.json()
    assert body["days"][0]["tokens_in"] == 300 and body["total_cost_inr"] == 0.0642
    assert body["calls"] == 3
