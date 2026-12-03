from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

Difficulty = Literal["basic", "intermediate", "advanced"]
QuestionType = Literal["mcq", "truefalse"]
GeneratorMode = Literal["bank", "template", "llm", "auto"]
TemplateName = Literal["statement", "odd_one_out", "cloze", "truefalse"]


class KnowledgeItem(BaseModel):
    id: str
    topics: list[str]
    difficulty: Difficulty
    question: str
    answer: str
    distractors: list[str]
    explanation: str
    claim: str | None = None
    misconception: str | None = None


class Question(BaseModel):
    id: str
    type: QuestionType
    prompt: str
    options: list[str]
    answer_index: int
    explanation: str
    difficulty: Difficulty
    topics: list[str]
    generator: Literal["bank", "template", "llm"] = "bank"
    template: TemplateName | None = None
    source_id: str | None = None
    evidence: str | None = None


class Quiz(BaseModel):
    topic: str
    generated_at: str
    questions: list[Question]
    meta: dict[str, object] = Field(default_factory=dict)


class QuizRequest(BaseModel):
    topic: str = Field(min_length=2, max_length=200)
    num_questions: int = Field(default=8, ge=1, le=20)
    difficulty: Difficulty | None = None
    types: list[QuestionType] = Field(default_factory=lambda: ["mcq", "truefalse"])
    seed: int | None = None
    paraphrased: bool = False
    generator: GeneratorMode = Field(
        default="auto",
        description="'template' = offline composition, 'bank' = curated items only, 'llm' = closed-book generation, 'auto' = llm when a key is set, template otherwise.",
    )


class DraftQuestion(BaseModel):
    """What the LLM is allowed to return. Validated against the retrieved knowledge before use."""

    source_id: str
    evidence: str
    prompt: str
    options: list[str]
    answer_index: int
    explanation: str


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")
