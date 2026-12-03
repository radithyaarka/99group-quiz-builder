from __future__ import annotations

import random
import re

from .models import KnowledgeItem, Question

PROPERTY = "the Indonesian property market"

CLOZE_TERMS: dict[str, list[str]] = {
    "legal": ["SHM", "HGB", "PPJB", "AJB", "PPAT"],
    "tax": ["BPHTB", "PBB", "PPN"],
    "finance": ["KPR", "SLIK OJK", "provisi", "appraisal"],
    "rate": ["fixed rate", "floating rate"],
    "subsidy": ["FLPP"],
    "investment": ["gross yield", "cap rate"],
}
ALL_TERMS = sorted({term for terms in CLOZE_TERMS.values() for term in terms}, key=len, reverse=True)


def _unique(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        key = " ".join(value.split()).lower()
        if key and key not in seen:
            seen.add(key)
            result.append(value.strip())
    return result


def _pick(values: list[str], count: int, rng: random.Random, exclude: str = "") -> list[str]:
    blocked = " ".join(exclude.split()).lower()
    pool = [value for value in _unique(values) if " ".join(value.split()).lower() != blocked]
    rng.shuffle(pool)
    return pool[:count]


def statement(item: KnowledgeItem, pool: list[KnowledgeItem], rng: random.Random) -> Question | None:
    """One true claim against three misconceptions from other items."""
    if not item.claim:
        return None
    distractors = _pick(
        [other.misconception or "" for other in pool if other.id != item.id],
        3,
        rng,
        item.claim,
    )
    if len(distractors) < 3:
        return None

    options = [item.claim, *distractors]
    rng.shuffle(options)
    return Question(
        id=f"tpl-statement-{item.id}",
        type="mcq",
        prompt=f"Which statement about {PROPERTY} is correct?",
        options=options,
        answer_index=options.index(item.claim),
        explanation=item.explanation,
        difficulty=item.difficulty,
        topics=item.topics,
        generator="template",
        template="statement",
        source_id=item.id,
        evidence=item.claim,
    )


def odd_one_out(item: KnowledgeItem, pool: list[KnowledgeItem], rng: random.Random) -> Question | None:
    """Three true claims against one misconception from the target item."""
    if not item.misconception:
        return None
    distractors = _pick(
        [other.claim or "" for other in pool if other.id != item.id],
        3,
        rng,
        item.misconception,
    )
    if len(distractors) < 3:
        return None

    options = [item.misconception, *distractors]
    rng.shuffle(options)
    return Question(
        id=f"tpl-odd-{item.id}",
        type="mcq",
        prompt=f"One of these statements is a common misconception about {PROPERTY}. Which one?",
        options=options,
        answer_index=options.index(item.misconception),
        explanation=item.explanation,
        difficulty=item.difficulty,
        topics=item.topics,
        generator="template",
        template="odd_one_out",
        source_id=item.id,
        evidence=item.misconception,
    )


def _find_terms(text: str) -> list[tuple[str, str, re.Match[str]]]:
    matches: list[tuple[str, str, re.Match[str]]] = []
    for category, terms in CLOZE_TERMS.items():
        for term in terms:
            pattern = re.compile(rf"(?<!\w){re.escape(term)}(?!\w)", re.IGNORECASE)
            found = list(pattern.finditer(text))
            if len(found) == 1:
                matches.append((category, term, found[0]))
    return matches


def cloze(item: KnowledgeItem, pool: list[KnowledgeItem], rng: random.Random) -> Question | None:
    """Mask one domain term in a true claim; distractors are terms from the same family."""
    text = item.claim or item.explanation
    if not text:
        return None
    matches = _find_terms(text)
    if not matches:
        return None

    category, term, match = rng.choice(matches)
    prompt_text = text[: match.start()] + "____" + text[match.end() :]
    distractors = _pick(
        [candidate for candidate in CLOZE_TERMS[category] if candidate.lower() != term.lower()],
        3,
        rng,
        term,
    )
    if len(distractors) < 3:
        others = [candidate for candidate in ALL_TERMS if candidate.lower() != term.lower()]
        distractors = _unique(distractors + _pick(others, 3 - len(distractors), rng, term))[:3]
    if len(distractors) < 3:
        return None

    options = [term, *distractors]
    rng.shuffle(options)
    return Question(
        id=f"tpl-cloze-{item.id}",
        type="mcq",
        prompt=f"Fill in the blank: {prompt_text}",
        options=options,
        answer_index=options.index(term),
        explanation=item.explanation,
        difficulty=item.difficulty,
        topics=item.topics,
        generator="template",
        template="cloze",
        source_id=item.id,
        evidence=text,
    )


BUILDERS = (statement, odd_one_out, cloze)


def build(
    item: KnowledgeItem,
    pool: list[KnowledgeItem],
    rng: random.Random,
    start: int = 0,
) -> Question | None:
    for offset in range(len(BUILDERS)):
        builder = BUILDERS[(start + offset) % len(BUILDERS)]
        question = builder(item, pool, rng)
        if question:
            return question
    return None
