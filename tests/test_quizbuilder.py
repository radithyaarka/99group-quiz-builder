from __future__ import annotations

import asyncio
from pathlib import Path

import httpx
import pytest

from quizbuilder.api import app
from quizbuilder.generator import generate_quiz
from quizbuilder.models import QuizRequest
from quizbuilder.retrieval import Retriever, load_kb
from quizbuilder.service import QuizService

KB_PATH = Path(__file__).resolve().parents[1] / "knowledge" / "property_kb.json"


@pytest.fixture(scope="module")
def retriever() -> Retriever:
    return Retriever(load_kb(KB_PATH))


def api_call(method: str, url: str, **kwargs):
    async def run():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.request(method, url, **kwargs)

    return asyncio.run(run())


def test_kb_loads_and_is_unique(retriever: Retriever) -> None:
    items = retriever.items
    assert len(items) >= 30
    ids = [item.id for item in items]
    assert len(ids) == len(set(ids))
    for item in items:
        assert item.topics
        assert len(item.distractors) >= 3
        assert len({item.answer, *item.distractors}) == len(item.distractors) + 1


def test_retrieval_finds_kpr_for_mortgage_query(retriever: Retriever) -> None:
    results = retriever.search("how much can I borrow for a KPR mortgage", limit=5)
    assert results
    assert any("kpr" in scored.item.topics for scored in results)


def test_retrieval_finds_legal_for_certificate_query(retriever: Retriever) -> None:
    results = retriever.search("difference between SHM and HGB certificate", limit=5)
    assert results
    top_topics = {topic for scored in results for topic in scored.item.topics}
    assert "legal" in top_topics


def test_quiz_shape_and_grounding(retriever: Retriever) -> None:
    quiz = generate_quiz(retriever, QuizRequest(topic="top skills of a property agent in 2025", num_questions=6))
    assert quiz.meta["seed"]
    assert len(quiz.questions) == 6
    kb_ids = {item.id for item in retriever.items}
    for question in quiz.questions:
        assert question.source_id in kb_ids
        assert question.answer_index < len(question.options)
        assert len(set(question.options)) == len(question.options)


def test_seed_makes_quiz_reproducible(retriever: Retriever) -> None:
    req = QuizRequest(topic="KPR tips", num_questions=5, seed=42)
    first = generate_quiz(retriever, req)
    second = generate_quiz(retriever, req)
    assert [q.model_dump() for q in first.questions] == [q.model_dump() for q in second.questions]


def test_template_mode_composes_new_questions(retriever: Retriever) -> None:
    quiz = generate_quiz(
        retriever,
        QuizRequest(topic="KPR tips for first-time buyers", num_questions=8, seed=7, generator="template"),
    )
    assert quiz.meta["generator"] == "template"
    assert quiz.meta["template_questions"] >= 1
    assert any(q.template in {"statement", "odd_one_out", "cloze"} for q in quiz.questions)
    assert len({q.source_id for q in quiz.questions}) == len(quiz.questions)

    items_by_id = {item.id: item for item in retriever.items}
    for question in quiz.questions:
        item = items_by_id[question.source_id]
        assert question.generator == "template"
        if question.type == "truefalse":
            assert question.options == ["True", "False"]
        elif question.template == "statement":
            assert question.options[question.answer_index] == item.claim
        elif question.template == "odd_one_out":
            assert question.options[question.answer_index] == item.misconception
        elif question.template == "cloze":
            assert question.options[question.answer_index].lower() in item.claim.lower()


def test_bank_mode_stays_available(retriever: Retriever) -> None:
    quiz = generate_quiz(retriever, QuizRequest(topic="KPR", num_questions=4, generator="bank"))
    assert quiz.meta["generator"] == "bank"
    assert all(question.generator == "bank" for question in quiz.questions)


def test_difficulty_filter_is_respected(retriever: Retriever) -> None:
    quiz = generate_quiz(retriever, QuizRequest(topic="KPR", num_questions=4, difficulty="advanced"))
    assert all(q.difficulty == "advanced" for q in quiz.questions)


def test_truefalse_questions_have_binary_options(retriever: Retriever) -> None:
    quiz = generate_quiz(retriever, QuizRequest(topic="legal certificate", num_questions=6, types=["truefalse"]))
    assert all(q.type == "truefalse" for q in quiz.questions)
    assert all(q.options == ["True", "False"] for q in quiz.questions)


def test_unknown_topic_still_returns_questions(retriever: Retriever) -> None:
    quiz = generate_quiz(retriever, QuizRequest(topic="zzzz nonsense topic", num_questions=4))
    assert len(quiz.questions) == 4


def test_api_endpoints() -> None:
    health = api_call("GET", "/api/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    response = api_call("POST", "/api/quizzes",
                        json={"topic": "property market updates in Jakarta", "num_questions": 5})
    assert response.status_code == 200
    body = response.json()
    assert body["topic"] == "property market updates in Jakarta"
    assert len(body["questions"]) == 5

    index = api_call("GET", "/")
    assert index.status_code == 200
    assert "Property quiz builder" in index.text


def test_api_rejects_empty_topic() -> None:
    response = api_call("POST", "/api/quizzes", json={"topic": "", "num_questions": 5})
    assert response.status_code == 422


def test_service_stats_reports_llm_state() -> None:
    stats = QuizService().stats()
    assert stats["items"] >= 30
    assert "llm_available" in stats
