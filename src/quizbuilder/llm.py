from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any

from .models import DraftQuestion, KnowledgeItem
from .paths import env_path

DEFAULT_BASE = "https://api.openai.com/v1"
DEFAULT_MODEL = "gpt-4o-mini"
TIMEOUT_SECONDS = 90

ENV_FILE = env_path()

GENERATION_PROMPT = """You write multiple-choice quiz questions about the Indonesian property industry for 99 Group employees.

You may only use the facts in the KNOWLEDGE block below. Treat it as closed book: if a fact is not in
the block, it does not exist for you. Never state a tax rate, bank rate, regulation name, or number
that is not written there.

For each question you must:
- pick one `source_id` from the block,
- copy an `evidence` string VERBATIM from that item (one sentence, character for character),
- write `prompt` in English, under 30 words, and not a copy of the item's own question,
- provide exactly 4 `options`, shuffled, with exactly one correct,
- give `answer_index` pointing at the correct option,
- give a one-sentence `explanation` that stays inside the same facts.

Reply with JSON only, no prose and no code fences:
{"questions": [{"source_id": str, "evidence": str, "prompt": str, "options": [str, str, str, str], "answer_index": int, "explanation": str}]}

KNOWLEDGE
"""

REPAIR_PROMPT = """Some of your questions were rejected by a validator. Rewrite them so they pass, using ONLY the
same KNOWLEDGE block.

Rejections:
{rejections}

Reply with JSON only, same schema as before."""

PARAPHRASE_PROMPT = (
    "You rewrite quiz questions for 99 Group employees. Rewrite each question prompt so it sounds "
    "natural and specific, keep the same meaning and difficulty, and never change the options or "
    "the answer index. Reply with JSON only: {\"items\": [{\"id\": str, \"prompt\": str}]}."
)


@dataclass(frozen=True)
class GenerationResult:
    drafts: list[DraftQuestion]
    raw_error: str | None = None


def _load_env_file() -> None:
    """Populate os.environ from .env without overriding real environment variables."""
    if not ENV_FILE.is_file():
        return
    for raw in ENV_FILE.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        name = name.strip()
        value = value.strip().strip('"').strip("'")
        if name and not os.environ.get(name):
            os.environ[name] = value


_load_env_file()


def llm_available() -> bool:
    return bool(os.environ.get("QUIZBUILDER_LLM_API_KEY") or os.environ.get("OPENAI_API_KEY"))


def _settings() -> tuple[str, str, str]:
    key = os.environ.get("QUIZBUILDER_LLM_API_KEY") or os.environ.get("OPENAI_API_KEY", "")
    base = os.environ.get("QUIZBUILDER_LLM_BASE_URL", DEFAULT_BASE).rstrip("/")
    model = os.environ.get("QUIZBUILDER_LLM_MODEL", DEFAULT_MODEL)
    return key, base, model


def model_name() -> str:
    return _settings()[2]


def _chat(system: str, user: str, temperature: float = 0.6) -> str | None:
    key, base, model = _settings()
    if not key:
        return None

    payload = {
        "model": model,
        "temperature": temperature,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
    }
    request = urllib.request.Request(
        f"{base}/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            body = json.loads(response.read().decode("utf-8"))
        return body["choices"][0]["message"]["content"]
    except (urllib.error.URLError, KeyError, ValueError, TimeoutError, json.JSONDecodeError):
        return None


def _knowledge_block(items: list[KnowledgeItem]) -> str:
    rows = [
        {
            "source_id": item.id,
            "difficulty": item.difficulty,
            "question": item.question,
            "answer": item.answer,
            "explanation": item.explanation,
            "claim": item.claim,
            "misconception": item.misconception,
        }
        for item in items
    ]
    return json.dumps(rows, indent=2, ensure_ascii=False)


def _parse_questions(content: str | None) -> tuple[list[DraftQuestion], str | None]:
    if content is None:
        return [], "no response from the model"
    try:
        parsed = json.loads(_strip_code_fence(content))
    except json.JSONDecodeError as exc:
        return [], f"invalid JSON: {exc.msg}"
    if not isinstance(parsed, dict) or not isinstance(parsed.get("questions"), list):
        return [], "missing questions array"

    drafts: list[DraftQuestion] = []
    for raw in parsed["questions"]:
        try:
            drafts.append(DraftQuestion(**raw))
        except (TypeError, ValueError) as exc:
            return drafts, f"schema mismatch: {exc}"
    return drafts, None


def generate_questions(
    topic: str,
    items: list[KnowledgeItem],
    count: int,
    rejections: list[str] | None = None,
) -> GenerationResult:
    """Closed-book generation: the model may only use the items passed in."""
    if not items:
        return GenerationResult([], "no knowledge items to ground on")

    system = GENERATION_PROMPT + _knowledge_block(items)
    user = f"Write {count} questions for the topic: {topic}."
    if rejections:
        user += "\n\n" + REPAIR_PROMPT.format(rejections="\n".join(rejections))

    drafts, error = _parse_questions(_chat(system, user))
    return GenerationResult(drafts, error)


def paraphrase_questions(questions: list[dict[str, Any]]) -> list[dict[str, Any]] | None:
    content = _chat(PARAPHRASE_PROMPT, json.dumps({"items": questions}, ensure_ascii=False), temperature=0.4)
    if content is None:
        return None
    try:
        parsed = json.loads(_strip_code_fence(content))
    except json.JSONDecodeError:
        return None
    return parsed.get("items") if isinstance(parsed, dict) else None


def _strip_code_fence(text: str) -> str:
    text = text.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[1] if "\n" in text else text
        if text.endswith("```"):
            text = text[:-3]
        text = text.removeprefix("json").strip()
    return text
