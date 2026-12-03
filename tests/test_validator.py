from __future__ import annotations

from pathlib import Path

import pytest

from quizbuilder import validator
from quizbuilder.llm import GenerationResult
from quizbuilder.models import DraftQuestion, QuizRequest
from quizbuilder.retrieval import Retriever, load_kb

KB_PATH = Path(__file__).resolve().parents[1] / "knowledge" / "property_kb.json"


@pytest.fixture(scope="module")
def items_by_id() -> dict:
    return {item.id: item for item in load_kb(KB_PATH)}


def grounded(items_by_id: dict) -> DraftQuestion:
    item = items_by_id["kpr-dti"]
    return DraftQuestion(
        source_id=item.id,
        evidence="Most lenders treat roughly 30% of monthly income as the safe ceiling for a KPR installment.",
        prompt="Before approving a KPR, what monthly installment share keeps a borrower safest?",
        options=["About half of take-home pay", "Around three in ten of monthly income",
                 "Up to four fifths of monthly income", "One tenth of monthly income"],
        answer_index=1,
        explanation="Most lenders treat around 30% of monthly income as the safe ceiling.",
    )


def test_grounded_question_is_accepted(items_by_id: dict) -> None:
    assert validator.validate(grounded(items_by_id), items_by_id) is None


def test_invented_number_is_rejected(items_by_id: dict) -> None:
    draft = grounded(items_by_id)
    draft.options[1] = "Around 47% of monthly income"
    rejection = validator.validate(draft, items_by_id)
    assert rejection is not None
    assert rejection.reason == "invented number"


def test_evidence_must_be_verbatim(items_by_id: dict) -> None:
    draft = grounded(items_by_id)
    draft.evidence = "Most lenders suggest you never spend more than half your income on a mortgage."
    rejection = validator.validate(draft, items_by_id)
    assert rejection is not None
    assert rejection.reason == "evidence not found in source"


def test_unknown_source_is_rejected(items_by_id: dict) -> None:
    draft = grounded(items_by_id)
    draft.source_id = "made-up-item"
    rejection = validator.validate(draft, items_by_id)
    assert rejection is not None
    assert rejection.reason == "unknown source id"


def test_bad_answer_index_is_rejected(items_by_id: dict) -> None:
    draft = grounded(items_by_id)
    draft.answer_index = 7
    rejection = validator.validate(draft, items_by_id)
    assert rejection is not None
    assert rejection.reason == "answer index out of range"


def test_duplicate_options_are_rejected(items_by_id: dict) -> None:
    draft = grounded(items_by_id)
    draft.options[2] = draft.options[1]
    rejection = validator.validate(draft, items_by_id)
    assert rejection is not None
    assert rejection.reason == "duplicate options"


def test_option_count_must_be_four(items_by_id: dict) -> None:
    draft = grounded(items_by_id)
    draft.options = draft.options[:3]
    draft.answer_index = 0
    rejection = validator.validate(draft, items_by_id)
    assert rejection is not None
    assert rejection.reason == "option count"


def test_generic_option_is_rejected(items_by_id: dict) -> None:
    draft = grounded(items_by_id)
    draft.options[2] = "None of the above"
    rejection = validator.validate(draft, items_by_id)
    assert rejection is not None
    assert rejection.reason == "generic option"


def test_short_evidence_is_rejected(items_by_id: dict) -> None:
    draft = grounded(items_by_id)
    draft.evidence = "30% is the ceiling."
    rejection = validator.validate(draft, items_by_id)
    assert rejection is not None
    assert rejection.reason == "evidence too short"


def test_copy_of_curated_question_is_rejected(items_by_id: dict) -> None:
    draft = grounded(items_by_id)
    draft.prompt = items_by_id["kpr-dti"].question
    rejection = validator.validate(draft, items_by_id)
    assert rejection is not None
    assert rejection.reason == "verbatim copy of curated question"


def test_distractor_as_grounded_as_answer_is_rejected(items_by_id: dict) -> None:
    draft = grounded(items_by_id)
    draft.options[0] = "Most lenders treat roughly 30% of monthly income as the safe ceiling"
    rejection = validator.validate(draft, items_by_id)
    assert rejection is not None
    assert rejection.reason == "distractor as grounded as the answer"


def test_validate_many_dedupes_sources(items_by_id: dict) -> None:
    first = grounded(items_by_id)
    second = grounded(items_by_id)
    second.prompt = "Which share of monthly income keeps a KPR payment bearable for most lenders?"
    accepted, rejected = validator.validate_many([first, second], items_by_id)
    assert len(accepted) == 1
    assert rejected[0].reason == "duplicate source in one quiz"


def test_llm_mode_falls_back_to_bank_without_key(items_by_id: dict, monkeypatch) -> None:
    from quizbuilder.generator import generate_quiz

    monkeypatch.setattr("quizbuilder.llm.llm_available", lambda: False)
    retriever = Retriever(list(items_by_id.values()))
    quiz = generate_quiz(retriever, QuizRequest(topic="KPR", num_questions=3, generator="auto"))
    assert quiz.meta["generator"] == "bank"


def test_llm_mode_tops_up_when_validator_rejects(items_by_id: dict, monkeypatch) -> None:
    from quizbuilder.generator import generate_llm_quiz

    bad = grounded(items_by_id)
    bad.options[1] = "Around 47% of monthly income"
    good = grounded(items_by_id)

    calls: list[int] = []

    def fake(topic, items, count, rejections=None):
        calls.append(len(calls))
        if len(calls) == 1:
            return GenerationResult([bad], None)
        return GenerationResult([good], None)

    monkeypatch.setattr("quizbuilder.llm.generate_questions", fake)
    retriever = Retriever(list(items_by_id.values()))
    quiz = generate_llm_quiz(retriever, QuizRequest(topic="KPR", num_questions=2, generator="llm"))
    assert len(quiz.questions) == 2
    assert quiz.meta["llm_questions"] == 1
    assert quiz.meta["bank_topup"] == 1
    assert any("invented number" in row for row in quiz.meta["rejections"])


def test_llm_failure_returns_bank(items_by_id: dict, monkeypatch) -> None:
    from quizbuilder.generator import generate_llm_quiz

    monkeypatch.setattr("quizbuilder.llm.generate_questions", lambda *a, **k: GenerationResult([], "timeout"))
    retriever = Retriever(list(items_by_id.values()))
    quiz = generate_llm_quiz(retriever, QuizRequest(topic="KPR", num_questions=3, generator="llm"))
    assert quiz.meta["generator"] == "bank"
    assert quiz.meta["fallback_reason"] == "timeout"
    assert len(quiz.questions) == 3


def test_grounding_does_not_starve_on_narrow_difficulty(items_by_id: dict) -> None:
    from quizbuilder.generator import _grounding

    retriever = Retriever(list(items_by_id.values()))
    req = QuizRequest(topic="legal certificate SHM and HGB", num_questions=5, difficulty="advanced")
    grounding = _grounding(retriever, req)
    assert len(grounding) >= 3
    assert any(item.id == "legal-ajb" for item in grounding)


def test_repair_feedback_lists_used_sources() -> None:
    from quizbuilder.generator import _repair_feedback

    feedback = _repair_feedback([], {"kpr-dti", "legal-shm"})
    assert any("kpr-dti" in line for line in feedback)


def test_thin_topic_gets_enough_grounding(items_by_id: dict) -> None:
    from quizbuilder.generator import _grounding

    retriever = Retriever(list(items_by_id.values()))
    req = QuizRequest(topic="Banking in Indonesia", num_questions=8)
    grounding = _grounding(retriever, req)
    assert len(grounding) >= 8


def test_banking_synonym_expands_to_mortgage_items(items_by_id: dict) -> None:
    from quizbuilder.retrieval import expanded_tokens

    tokens = expanded_tokens("Banking in Indonesia")
    assert "kpr" in tokens
    assert "mortgage" in tokens
