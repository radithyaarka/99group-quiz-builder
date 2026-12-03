from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from . import llm
from .generator import generate_quiz
from .models import Quiz, QuizRequest
from .retrieval import Retriever, load_kb

KB_PATH = Path(__file__).resolve().parents[2] / "knowledge" / "property_kb.json"


@lru_cache(maxsize=1)
def get_retriever() -> Retriever:
    return Retriever(load_kb(KB_PATH))


class QuizService:
    def __init__(self, retriever: Retriever | None = None) -> None:
        self.retriever = retriever or get_retriever()

    def generate(self, req: QuizRequest) -> Quiz:
        quiz = generate_quiz(self.retriever, req)
        if req.paraphrased and llm.llm_available():
            quiz = self._apply_paraphrase(quiz)
        return quiz

    def _apply_paraphrase(self, quiz: Quiz) -> Quiz:
        items = [{"id": q.id, "prompt": q.prompt} for q in quiz.questions]
        rewritten = llm.paraphrase_questions(items)
        if not rewritten:
            quiz.meta["paraphrase"] = "unavailable"
            return quiz
        by_id = {r["id"]: r["prompt"] for r in rewritten if isinstance(r, dict) and "prompt" in r}
        for q in quiz.questions:
            if q.id in by_id:
                q.prompt = by_id[q.id]
        quiz.meta["paraphrase"] = "llm"
        return quiz

    def topics(self) -> list[str]:
        return self.retriever.topics()

    def stats(self) -> dict[str, object]:
        items = self.retriever.items
        by_difficulty: dict[str, int] = {}
        for item in items:
            by_difficulty[item.difficulty] = by_difficulty.get(item.difficulty, 0) + 1
        return {
            "items": len(items),
            "topics": len(self.retriever.topics()),
            "by_difficulty": by_difficulty,
            "llm_available": llm.llm_available(),
            "llm_model": llm._settings()[2],
        }
