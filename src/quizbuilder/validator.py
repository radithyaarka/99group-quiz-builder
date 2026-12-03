from __future__ import annotations

import re
from dataclasses import dataclass

from .models import DraftQuestion, KnowledgeItem

NUMBER_RE = re.compile(r"\d+(?:[.,]\d+)?")
WORD_RE = re.compile(r"[a-z']{4,}")
MIN_OPTIONS = 4
MAX_OPTIONS = 4
MIN_EVIDENCE_WORDS = 8
BANNED_OPTIONS = {
    "all of the above",
    "none of the above",
    "all the above",
    "none the above",
    "both a and b",
    "both a and c",
}

STOP = {
    "this", "that", "with", "from", "they", "their", "have", "been", "when", "what", "which",
    "will", "would", "could", "should", "about", "because", "there", "these", "those", "than",
    "then", "into", "onto", "your", "does", "doing", "also", "most", "more", "less", "some",
}


@dataclass(frozen=True)
class Rejection:
    source_id: str
    reason: str
    detail: str

    def as_row(self) -> str:
        return f"{self.source_id}: {self.reason} ({self.detail})"


def normalize(text: str) -> str:
    """Lowercase, collapse whitespace, drop punctuation that models reflow freely."""
    cleaned = text.lower().replace("\u2019", "'").replace("\u2018", "'")
    cleaned = re.sub(r"[^a-z0-9%.,'\s]", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned.strip()


def numbers_in(text: str) -> set[str]:
    """Normalise 30%, 30 %, 30.0 to one token so formatting differences do not reject good facts."""
    found: set[str] = set()
    for raw in NUMBER_RE.findall(text):
        token = raw.replace(",", ".")
        if token.endswith(".0"):
            token = token[:-2]
        found.add(token)
    return found


def content_words(text: str) -> set[str]:
    return {w for w in WORD_RE.findall(text.lower()) if w not in STOP}


def _kb_numbers(item: KnowledgeItem) -> set[str]:
    blob = " ".join(
        [item.question, item.answer, item.explanation, item.claim or "", item.misconception or "", *item.distractors]
    )
    return numbers_in(blob)


def check_schema(draft: DraftQuestion) -> Rejection | None:
    if not draft.prompt.strip():
        return Rejection(draft.source_id, "empty prompt", "")
    if not (MIN_OPTIONS <= len(draft.options) <= MAX_OPTIONS):
        return Rejection(draft.source_id, "option count", f"{len(draft.options)} options")
    if len({o.strip().lower() for o in draft.options}) != len(draft.options):
        return Rejection(draft.source_id, "duplicate options", "")
    if not 0 <= draft.answer_index < len(draft.options):
        return Rejection(draft.source_id, "answer index out of range", str(draft.answer_index))
    if any(not o.strip() for o in draft.options):
        return Rejection(draft.source_id, "empty option", "")
    for option in draft.options:
        if option.strip().lower().rstrip(".") in BANNED_OPTIONS:
            return Rejection(draft.source_id, "generic option", option.strip()[:40])
    return None


def check_evidence(draft: DraftQuestion, item: KnowledgeItem) -> Rejection | None:
    """The draft must quote a real sentence from the item it claims to be grounded in."""
    evidence = normalize(draft.evidence)
    if len(evidence.split()) < MIN_EVIDENCE_WORDS:
        return Rejection(draft.source_id, "evidence too short", f"{len(evidence.split())} words")

    corpus = normalize(
        " ".join([item.question, item.answer, item.explanation, item.claim or "", item.misconception or ""])
    )
    if evidence not in corpus:
        return Rejection(draft.source_id, "evidence not found in source", evidence[:80])
    return None


def check_numbers(draft: DraftQuestion, item: KnowledgeItem) -> Rejection | None:
    """Any number the draft introduces must already exist in the source item."""
    allowed = _kb_numbers(item)
    used_text = " ".join([draft.prompt, *draft.options, draft.explanation])
    used = numbers_in(used_text)

    percentages_in_options = sum(1 for o in draft.options if "%" in o)
    if percentages_in_options == len(draft.options):
        return Rejection(draft.source_id, "every option is a percentage", "")

    unsupported = used - allowed
    if unsupported:
        return Rejection(draft.source_id, "invented number", ", ".join(sorted(unsupported)))
    return None


def check_answer_is_grounded(draft: DraftQuestion, item: KnowledgeItem) -> Rejection | None:
    """The correct option must share real vocabulary with the item's answer or explanation."""
    correct = normalize(draft.options[draft.answer_index])
    answer_words = content_words(item.answer + " " + item.explanation + " " + (item.claim or ""))
    option_words = content_words(correct)

    if not option_words:
        return Rejection(draft.source_id, "correct option is empty of content", "")
    if not (option_words & answer_words):
        return Rejection(draft.source_id, "correct option unrelated to source", correct[:80])
    return None


def check_single_best_answer(draft: DraftQuestion, item: KnowledgeItem) -> Rejection | None:
    """No distractor may be as grounded as the correct option."""
    correct_words = content_words(draft.options[draft.answer_index])
    grounding = content_words(item.answer + " " + item.explanation + " " + (item.claim or ""))

    for idx, option in enumerate(draft.options):
        if idx == draft.answer_index:
            continue
        overlap = content_words(option) & grounding
        if len(overlap) >= max(3, len(correct_words)):
            return Rejection(draft.source_id, "distractor as grounded as the answer", normalize(option)[:60])
    return None


def check_not_a_duplicate(draft: DraftQuestion, item: KnowledgeItem) -> Rejection | None:
    """A generated question may not be a near-copy of the curated one it came from."""
    ratio_source = content_words(draft.prompt)
    ratio_target = content_words(item.question)
    if not ratio_source or not ratio_target:
        return None
    overlap = len(ratio_source & ratio_target) / max(len(ratio_source), 1)
    if overlap > 0.85:
        return Rejection(draft.source_id, "verbatim copy of curated question", f"{overlap:.0%} overlap")
    return None


CHECKS = (
    check_evidence,
    check_numbers,
    check_answer_is_grounded,
    check_single_best_answer,
    check_not_a_duplicate,
)


def validate(draft: DraftQuestion, items_by_id: dict[str, KnowledgeItem]) -> Rejection | None:
    item = items_by_id.get(draft.source_id)
    if item is None:
        return Rejection(draft.source_id, "unknown source id", "")
    rejection = check_schema(draft)
    if rejection:
        return rejection
    for check in CHECKS:
        rejection = check(draft, item)
        if rejection:
            return rejection
    return None


def validate_many(
    drafts: list[DraftQuestion],
    items_by_id: dict[str, KnowledgeItem],
    seen_sources: set[str] | None = None,
) -> tuple[list[DraftQuestion], list[Rejection]]:
    """Validate drafts, sharing `seen_sources` across repair rounds so one item is not reused."""
    seen = seen_sources if seen_sources is not None else set()
    accepted: list[DraftQuestion] = []
    rejected: list[Rejection] = []
    for draft in drafts:
        rejection = validate(draft, items_by_id)
        if rejection is None and draft.source_id in seen:
            rejection = Rejection(draft.source_id, "duplicate source in one quiz", "")
        if rejection:
            rejected.append(rejection)
            continue
        seen.add(draft.source_id)
        accepted.append(draft)
    return accepted, rejected
