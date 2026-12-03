from __future__ import annotations

import random
from typing import Literal

from . import llm, templates
from .models import Difficulty, DraftQuestion, KnowledgeItem, Question, Quiz, QuizRequest, now_iso
from .retrieval import Retriever, Scored
from .validator import Rejection, validate_many


def _shuffle_options(answer: str, distractors: list[str], rng: random.Random) -> tuple[list[str], int]:
    options = [answer, *distractors]
    rng.shuffle(options)
    return options, options.index(answer)


def build_mcq(item_id: str, item_question: str, answer: str, distractors: list[str],
              explanation: str, difficulty: Difficulty, topics: list[str],
              rng: random.Random) -> Question:
    options, answer_index = _shuffle_options(answer, distractors, rng)
    return Question(
        id=item_id,
        type="mcq",
        prompt=item_question,
        options=options,
        answer_index=answer_index,
        explanation=explanation,
        difficulty=difficulty,
        topics=topics,
        generator="bank",
        source_id=item_id,
    )


def build_truefalse(item_id: str, item_claim: str, item_misconception: str | None,
                    explanation: str, difficulty: Difficulty, topics: list[str],
                    rng: random.Random, generator: Literal["bank", "template"] = "bank") -> Question:
    if item_misconception and rng.random() < 0.5:
        prompt = item_misconception
        answer_index = 1
    else:
        prompt = item_claim
        answer_index = 0
    return Question(
        id=item_id,
        type="truefalse",
        prompt=f"True or false: {prompt}",
        options=["True", "False"],
        answer_index=answer_index,
        explanation=explanation,
        difficulty=difficulty,
        topics=topics,
        generator=generator,
        template="truefalse",
        source_id=item_id,
    )


def _select(retriever: Retriever, req: QuizRequest) -> tuple[list[Scored], list[float]]:
    wanted = max(req.num_questions * 4, req.num_questions)
    ranked = retriever.search(req.topic, limit=wanted)
    if req.difficulty:
        ranked = [s for s in ranked if s.item.difficulty == req.difficulty]

    usable = [s for s in ranked if s.score > 0]
    if len(usable) < req.num_questions:
        seen = {s.item.id for s in usable}
        for item in retriever.items:
            if req.difficulty and item.difficulty != req.difficulty:
                continue
            if item.id in seen:
                continue
            usable.append(Scored(item=item, score=0.0))
            seen.add(item.id)
            if len(usable) >= req.num_questions:
                break

    if len(usable) < req.num_questions:
        seen = {s.item.id for s in usable}
        for item in retriever.items:
            if item.id not in seen:
                usable.append(Scored(item=item, score=0.0))
                seen.add(item.id)
            if len(usable) >= req.num_questions:
                break

    chosen = usable[: req.num_questions]
    return chosen, [round(s.score, 3) for s in chosen]


def _bank_questions(scored: list[Scored], req: QuizRequest, seed: int) -> list[Question]:
    rng = random.Random(seed)
    types = req.types or ["mcq"]
    questions: list[Question] = []
    for idx, scored_item in enumerate(scored):
        item = scored_item.item
        kind = types[idx % len(types)]
        if kind == "truefalse" and item.claim and item.misconception:
            questions.append(
                build_truefalse(item.id, item.claim, item.misconception, item.explanation,
                                item.difficulty, item.topics, rng)
            )
        else:
            questions.append(
                build_mcq(item.id, item.question, item.answer, item.distractors, item.explanation,
                          item.difficulty, item.topics, rng)
            )
    return questions


def _template_questions(scored: list[Scored], req: QuizRequest, seed: int,
                        pool: list[KnowledgeItem]) -> list[Question]:
    """Compose new prompts from KB facts; fall back to a curated item only when a template cannot be built."""
    rng = random.Random(seed)
    types = req.types or ["mcq"]
    questions: list[Question] = []
    for idx, scored_item in enumerate(scored):
        item = scored_item.item
        kind = types[idx % len(types)]
        if kind == "truefalse" and item.claim and item.misconception:
            questions.append(
                build_truefalse(item.id, item.claim, item.misconception, item.explanation,
                                item.difficulty, item.topics, rng, generator="template")
            )
            continue

        question = templates.build(item, pool, rng, start=idx)
        if question is None:
            question = build_mcq(item.id, item.question, item.answer, item.distractors,
                                 item.explanation, item.difficulty, item.topics, rng)
        questions.append(question)
    return questions


def _llm_questions(drafts: list[DraftQuestion], items_by_id: dict[str, object]) -> list[Question]:
    questions: list[Question] = []
    for draft in drafts:
        item = items_by_id[draft.source_id]
        questions.append(
            Question(
                id=f"llm-{item.id}",
                type="mcq",
                prompt=draft.prompt.strip(),
                options=draft.options,
                answer_index=draft.answer_index,
                explanation=draft.explanation.strip(),
                difficulty=item.difficulty,
                topics=item.topics,
                generator="llm",
                source_id=item.id,
                evidence=draft.evidence.strip(),
            )
        )
    return questions


def generate_bank_quiz(retriever: Retriever, req: QuizRequest) -> Quiz:
    seed = req.seed if req.seed is not None else random.randrange(1, 10**9)
    chosen, top_scores = _select(retriever, req)
    return Quiz(
        topic=req.topic,
        generated_at=now_iso(),
        questions=_bank_questions(chosen, req, seed),
        meta={
            "seed": seed,
            "count": len(chosen),
            "difficulty": req.difficulty,
            "types": req.types,
            "retrieval": "tfidf-local",
            "generator": "bank",
            "top_scores": top_scores,
        },
    )


def generate_template_quiz(retriever: Retriever, req: QuizRequest) -> Quiz:
    seed = req.seed if req.seed is not None else random.randrange(1, 10**9)
    chosen, top_scores = _select(retriever, req)
    questions = _template_questions(chosen, req, seed, retriever.items)
    template_count = sum(1 for question in questions if question.generator == "template")
    return Quiz(
        topic=req.topic,
        generated_at=now_iso(),
        questions=questions,
        meta={
            "seed": seed,
            "count": len(questions),
            "difficulty": req.difficulty,
            "types": req.types,
            "retrieval": "tfidf-local",
            "generator": "template",
            "template_questions": template_count,
            "bank_fallback": len(questions) - template_count,
            "top_scores": top_scores,
        },
    )


def _grounding(retriever: Retriever, req: QuizRequest) -> list:
    """Relevance first; difficulty is a preference, and a thin topic still gets enough material."""
    wanted = max(req.num_questions * 3, 10)
    candidates = retriever.search(req.topic, limit=wanted)
    if req.difficulty:
        strict = [s for s in candidates if s.item.difficulty == req.difficulty]
        minimum = max(3, req.num_questions // 2)
        if len(strict) >= minimum:
            candidates = strict
        elif strict:
            rest = [s for s in candidates if s not in strict]
            candidates = strict + rest

    items = [s.item for s in candidates][: max(req.num_questions + 3, 8)]

    min_grounding = max(6, req.num_questions)
    if len(items) < min_grounding:
        seen = {item.id for item in items}
        for item in retriever.items:
            if item.id in seen:
                continue
            items.append(item)
            seen.add(item.id)
            if len(items) >= min_grounding:
                break
    return items


def generate_llm_quiz(retriever: Retriever, req: QuizRequest, max_rounds: int = 2) -> Quiz:
    """Closed-book generation with validation, top-up from the bank, and a repair round."""
    seed = req.seed if req.seed is not None else random.randrange(1, 10**9)

    grounding = _grounding(retriever, req)
    items_by_id = {item.id: item for item in grounding}
    if not grounding:
        return _fallback_quiz(retriever, req, "no knowledge items matched the topic")

    accepted: list[DraftQuestion] = []
    rejections: list[Rejection] = []
    seen_sources: set[str] = set()
    needed = req.num_questions

    for round_index in range(max_rounds):
        result = llm.generate_questions(
            req.topic,
            grounding,
            needed - len(accepted),
            rejections=_repair_feedback(rejections, seen_sources) if round_index else None,
        )
        if result.raw_error and not result.drafts:
            return _fallback_quiz(retriever, req, result.raw_error)

        kept, rejected = validate_many(result.drafts, items_by_id, seen_sources)
        rejections.extend(rejected)
        accepted.extend(kept)

        if len(accepted) >= needed:
            accepted = accepted[:needed]
            break
        if not result.drafts:
            break

    questions = _llm_questions(accepted, items_by_id)
    llm_count = len(questions)

    if len(questions) < req.num_questions:
        used = {q.source_id for q in questions}
        bank_pool = [s for s in retriever.search(req.topic, limit=req.num_questions * 2) if s.item.id not in used]
        if req.difficulty:
            bank_pool = [s for s in bank_pool if s.item.difficulty == req.difficulty] or bank_pool
        missing = req.num_questions - len(questions)
        questions.extend(_bank_questions(bank_pool[:missing], req, seed + 1))

    return Quiz(
        topic=req.topic,
        generated_at=now_iso(),
        questions=questions,
        meta={
            "seed": seed,
            "count": len(questions),
            "difficulty": req.difficulty,
            "generator": "llm",
            "llm_questions": llm_count,
            "bank_topup": len(questions) - llm_count,
            "rejections": [r.as_row() for r in rejections],
            "retrieval": "tfidf-local",
        },
    )


def _repair_feedback(rejections: list[Rejection], seen_sources: set[str]) -> list[str]:
    feedback = [r.as_row() for r in rejections[-8:]]
    if seen_sources:
        feedback.append("already used source_id: " + ", ".join(sorted(seen_sources)))
    return feedback


def _fallback_quiz(retriever: Retriever, req: QuizRequest, error: str) -> Quiz:
    quiz = generate_bank_quiz(retriever, req)
    quiz.meta["generator"] = "bank"
    quiz.meta["fallback_reason"] = error
    return quiz


def generate_quiz(retriever: Retriever, req: QuizRequest) -> Quiz:
    if req.generator == "bank":
        return generate_bank_quiz(retriever, req)
    if req.generator == "template":
        return generate_template_quiz(retriever, req)
    if req.generator == "llm":
        return generate_llm_quiz(retriever, req)
    if llm.llm_available():
        return generate_llm_quiz(retriever, req)
    return generate_template_quiz(retriever, req)
