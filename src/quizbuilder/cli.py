from __future__ import annotations

import argparse
import json

from .models import QuizRequest
from .service import QuizService


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate a property-industry quiz for 99 Group employees.")
    parser.add_argument("topic", help="Quiz topic, e.g. 'Top skills of a property agent in 2025'")
    parser.add_argument("--num", type=int, default=8, help="Number of questions (1-20)")
    parser.add_argument("--difficulty", choices=["basic", "intermediate", "advanced"])
    parser.add_argument("--types", default="mcq,truefalse", help="Comma-separated: mcq,truefalse")
    parser.add_argument("--seed", type=int)
    parser.add_argument("--paraphrase", action="store_true", help="Use the LLM rewriter when a key is configured")
    parser.add_argument("--generator", choices=["auto", "llm", "template", "bank"], default="auto",
                        help="auto = LLM when a key is set, template otherwise")
    parser.add_argument("--out", help="Write the quiz JSON to this path")
    args = parser.parse_args()

    kinds = [t.strip() for t in args.types.split(",") if t.strip()]
    req = QuizRequest(
        topic=args.topic,
        num_questions=args.num,
        difficulty=args.difficulty,
        types=kinds or ["mcq"],
        seed=args.seed,
        paraphrased=args.paraphrase,
        generator=args.generator,
    )
    quiz = QuizService().generate(req)
    payload = json.dumps(quiz.model_dump(), indent=2, ensure_ascii=False)

    if args.out:
        with open(args.out, "w", encoding="utf-8") as handle:
            handle.write(payload + "\n")
        print(f"wrote {len(quiz.questions)} questions to {args.out}")
    else:
        print(payload)


if __name__ == "__main__":
    main()
