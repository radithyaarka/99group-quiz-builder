#!/usr/bin/env python
"""Offline evaluation for the quiz builder.

Runs the deterministic template generator over a fixed topic set and checks
retrieval routing, grounding, template answer correctness, true/false
correctness, determinism, and difficulty precision. No network, no API key.

Usage:
    python scripts/eval_offline.py
    python scripts/eval_offline.py --check   # exit 1 when a metric falls below threshold
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from quizbuilder.generator import generate_quiz  # noqa: E402
from quizbuilder.models import QuizRequest  # noqa: E402
from quizbuilder.retrieval import Retriever, load_kb  # noqa: E402

TOPICS_PATH = ROOT / "eval" / "topics.jsonl"
RESULTS_PATH = ROOT / "eval" / "results.json"
KB_PATH = ROOT / "knowledge" / "property_kb.json"

THRESHOLDS = {
    "count_complete": 1.0,
    "grounded_sources": 1.0,
    "unique_sources": 1.0,
    "valid_options": 1.0,
    "template_answers_correct": 1.0,
    "truefalse_correct": 1.0,
    "deterministic": 1.0,
    "retrieval_hit_at_5": 0.90,
    "difficulty_precision": 0.75,
}

CHECKS = (
    "count_complete",
    "grounded_sources",
    "unique_sources",
    "valid_options",
    "template_answers_correct",
    "truefalse_correct",
)


def load_cases() -> list[dict]:
    rows = []
    for line in TOPICS_PATH.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


def check_quiz(quiz, request, items_by_id: dict) -> tuple[list[str], dict[str, bool]]:
    problems: list[str] = []
    checks = {name: True for name in CHECKS}

    if len(quiz.questions) != request.num_questions:
        checks["count_complete"] = False
        problems.append(f"count {len(quiz.questions)} != {request.num_questions}")

    sources = [q.source_id for q in quiz.questions]
    if any(source not in items_by_id for source in sources):
        checks["grounded_sources"] = False
        problems.append("ungrounded source")
    if len(set(sources)) != len(sources):
        checks["unique_sources"] = False
        problems.append("duplicate source")

    for question in quiz.questions:
        item = items_by_id.get(question.source_id)
        if question.type == "mcq":
            if len(question.options) != 4:
                checks["valid_options"] = False
                problems.append(f"{question.id}: option count")
            if len({option.strip().lower() for option in question.options}) != len(question.options):
                checks["valid_options"] = False
                problems.append(f"{question.id}: duplicate options")
            if any(not option.strip() for option in question.options):
                checks["valid_options"] = False
                problems.append(f"{question.id}: empty option")
            if not 0 <= question.answer_index < len(question.options):
                checks["valid_options"] = False
                problems.append(f"{question.id}: answer index")
                continue

            answer = question.options[question.answer_index]
            if question.template == "statement":
                correct = bool(item and item.claim and answer == item.claim)
            elif question.template == "odd_one_out":
                correct = bool(item and item.misconception and answer == item.misconception)
            elif question.template == "cloze":
                correct = bool(item and item.claim and answer.lower() in item.claim.lower())
            elif question.template is None and question.generator == "bank":
                correct = True
            else:
                correct = False
            if not correct:
                checks["template_answers_correct"] = False
                problems.append(f"{question.id}: template answer")
        elif question.type == "truefalse":
            if question.options != ["True", "False"]:
                checks["truefalse_correct"] = False
                problems.append(f"{question.id}: true/false options")
            expected = None
            if item and item.claim and question.prompt == f"True or false: {item.claim}":
                expected = 0
            if item and item.misconception and question.prompt == f"True or false: {item.misconception}":
                expected = 1
            if expected is None or question.answer_index != expected:
                checks["truefalse_correct"] = False
                problems.append(f"{question.id}: true/false answer")
    return problems, checks


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true", help="fail when metrics drop below threshold")
    args = parser.parse_args()

    cases = load_cases()
    retriever = Retriever(load_kb(KB_PATH))
    items_by_id = {item.id: item for item in retriever.items}

    rows: list[dict] = []
    totals = {name: 0 for name in CHECKS}
    totals.update(
        {
            "questions": 0,
            "deterministic": 0,
            "retrieval_hit_at_5": 0,
            "difficulty_asked": 0,
            "difficulty_matched": 0,
        }
    )

    for case in cases:
        topic = case["topic"]
        request = QuizRequest(topic=topic, num_questions=8, seed=7, generator="template")
        quiz = generate_quiz(retriever, request)
        problems, checks = check_quiz(quiz, request, items_by_id)

        sources = [q.source_id for q in quiz.questions]
        top5 = retriever.search(topic, limit=5)
        checks["retrieval_hit_at_5"] = any(
            set(scored.item.topics) & set(case["expected_tags"]) for scored in top5
        )

        rerun = generate_quiz(retriever, QuizRequest(topic=topic, num_questions=8, seed=7, generator="template"))
        checks["deterministic"] = [q.model_dump() for q in quiz.questions] == [
            q.model_dump() for q in rerun.questions
        ]

        difficulty_quiz = generate_quiz(
            retriever,
            QuizRequest(topic=topic, num_questions=4, seed=7, difficulty="basic", generator="template"),
        )
        matched = sum(1 for q in difficulty_quiz.questions if q.difficulty == "basic")

        templates = Counter(q.template or "bank" for q in quiz.questions)
        rows.append(
            {
                "topic": topic,
                "questions": len(quiz.questions),
                "unique_sources": len(set(sources)),
                "retrieval_hit_at_5": checks["retrieval_hit_at_5"],
                "difficulty_matched": f"{matched}/{len(difficulty_quiz.questions)}",
                "templates": dict(templates),
                "problems": problems,
            }
        )
        totals["questions"] += len(quiz.questions)
        totals["difficulty_asked"] += len(difficulty_quiz.questions)
        totals["difficulty_matched"] += matched
        for key, value in checks.items():
            totals[key] += int(value)

    metrics = {name: totals[name] / len(cases) for name in CHECKS}
    metrics["deterministic"] = totals["deterministic"] / len(cases)
    metrics["retrieval_hit_at_5"] = totals["retrieval_hit_at_5"] / len(cases)
    metrics["difficulty_precision"] = totals["difficulty_matched"] / totals["difficulty_asked"]
    metrics = {name: round(value, 3) for name, value in metrics.items()}

    payload = {
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "generator": "template",
        "seed": 7,
        "cases": len(cases),
        "questions": totals["questions"],
        "metrics": metrics,
        "thresholds": THRESHOLDS,
        "rows": rows,
    }
    RESULTS_PATH.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    print("| Topic | Q | Unique | hit@5 | Difficulty | Templates |")
    print("| --- | --- | --- | --- | --- | --- |")
    for row in rows:
        templates = ", ".join(f"{name} {count}" for name, count in sorted(row["templates"].items()))
        print(
            f"| {row['topic']} | {row['questions']} | {row['unique_sources']} | "
            f"{'yes' if row['retrieval_hit_at_5'] else 'no'} | {row['difficulty_matched']} | {templates} |"
        )
    print()
    print("| Metric | Result |")
    print("| --- | --- |")
    for name, value in metrics.items():
        print(f"| {name} | {value:.3f} |")

    failed = [name for name, floor in THRESHOLDS.items() if metrics[name] < floor]
    if failed:
        print("\nbelow threshold: " + ", ".join(failed))
        return 1 if args.check else 0
    print("\nall metrics meet their thresholds")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
