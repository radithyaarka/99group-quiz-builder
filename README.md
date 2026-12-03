# 99 Group Property Quiz Builder

[![CI](https://github.com/radithyaarka/99group-quiz-builder/actions/workflows/ci.yml/badge.svg)](https://github.com/radithyaarka/99group-quiz-builder/actions/workflows/ci.yml)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%20%7C%203.12-1f6feb)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/license-MIT-2ea44f)](LICENSE)

A quiz generator for 99 Group employees. You give it a topic, it writes a grounded quiz on Indonesian property-industry knowledge.

Built for **Section 2, Option C** of the 99 Group AI Aptitude Challenge.

## At a glance

| | |
| --- | --- |
| **Input** | any free-text topic, 1–20 questions, optional difficulty and question types |
| **Grounding** | 39 curated Indonesian property items; every question carries a `source_id` |
| **Anti-hallucination** | template mode is grounded by construction; every LLM draft passes six gates, fail-closed |
| **No key required** | deterministic `template` mode composes new questions offline; Gemini is optional |
| **Verified** | 32 offline tests with zero network calls; 12-topic template eval below |
| **Run** | `pip install -e ".[dev]"` then `uvicorn quizbuilder.api:app --reload` |
| **API docs** | interactive OpenAPI at `http://127.0.0.1:8000/docs` |

### How this meets the brief

| Brief requirement | Implementation | Evidence |
| --- | --- | --- |
| "any topic as the input" | free-text `topic` field; TF-IDF retrieval plus a domain synonym map | `src/quizbuilder/retrieval.py`; `test_retrieval_finds_*` |
| "quiz for 99 Group employees" | internal-learning UI with answer, grade, and explanations | `templates/index.html`, `static/app.js`; screenshots below |
| "property industry knowledge" | 39 curated items across KPR, legal, agent skills, Jakarta market, investment, and rental | `knowledge/property_kb.json`; `test_kb_loads_and_is_unique` |
| automated generation | one `POST /api/quizzes` returns a complete quiz; the CLI uses the same service | `src/quizbuilder/api.py`, `cli.py` |
| no invented facts | closed-book prompt, verbatim evidence, numeric guard, grounded answer, distractor check | `src/quizbuilder/validator.py`; `tests/test_validator.py` |
| reproducible | seeded bank mode, offline tests and eval, CI on Python 3.10 and 3.12 | `scripts/eval_offline.py`, `.github/workflows/ci.yml` |

```
$ quizbuilder "Top skills of a property agent in 2025" --num 8
wrote 8 questions to quiz.json
```

![Home](docs/ui-home.png)
![Generated quiz](docs/ui-quiz.png)
![Graded quiz](docs/ui-graded.png)

---

## Why it is built this way

The brief asks for a system that "generates a quiz for 99 Group employees on property industry knowledge based on any topic as the input". Two design choices follow from that sentence:

1. **The topic is free text, not a fixed menu.** So retrieval has to tolerate whatever phrasing an employee types. The topic "Top skills of a property agent in 2025" is not a category — it is a question about the market.
2. **The quiz is for employees, so a wrong answer must teach something.** A generic LLM call would happily invent plausible Indonesian property facts, and some of them would be wrong. Property knowledge is exactly the domain where a confident hallucination (a tax rate, a title type, a yield formula) is worse than no question at all.

So the generator is **closed-book retrieval-grounded generation**. 39 curated knowledge items live in
`knowledge/property_kb.json`. The retriever picks the items relevant to the topic, the LLM writes new
questions from those items and nothing else, and a validator checks every question before it reaches
the quiz. A question that cannot be traced to a real sentence in the KB is dropped, and if too few
survive, the quiz is topped up from the curated bank rather than shipping a short quiz.

The offline path is a generator, not a selector. Three deterministic templates compose new prompts
from the KB — a true-statement question against misconceptions, an odd-one-out misconception question,
and a fill-in-the-blank over domain terms — and the curated bank is only the fallback when a template
cannot be grounded.

One pipeline, four modes:

- `template` — deterministic, no network. Composes statement, odd-one-out, and cloze questions from KB facts.
- `bank` — deterministic curated selection, used when a template cannot be grounded.
- `llm` — Gemini writes new questions from the retrieved items, then `validator.py` gates them.
- `auto` (default) — uses `llm` when a key is configured, falls back to `template` otherwise.

## How it works

```mermaid
flowchart LR
    T["topic (free text)"] --> R["TF-IDF retriever<br/>39 items + domain synonyms"]
    R --> G["grounding set<br/>6–10 items"]
    G --> TPL["template generator<br/>statement / odd-one-out / cloze"]
    G --> B["bank generator<br/>curated fallback"]
    G --> L["LLM generator<br/>closed book"]
    L --> V["validator<br/>six gates"]
    V -->|accepted| Q["quiz JSON"]
    V -->|rejected| F["repair round"]
    F --> L
    TPL --> Q
    B --> Q
    Q --> U["web UI / CLI / API"]
```

```
topic text
    │
    ▼
Retriever (TF-IDF, local)          src/quizbuilder/retrieval.py
    │  scores 39 items against the query tokens,
    │  boosts items whose `topics` match the query,
    │  boosts items whose `difficulty` is named in the query
    ▼
Grounding set (6-10 items)         src/quizbuilder/generator.py
    │
    ├── template mode ─────────────────────────────┐
    │     statement / odd-one-out / cloze            │
    │     built from claim, misconception, terms     │
    │                                                │
    ├── bank mode ──────────────────────────────┐    │
    │     curated question + 3 distractors       │    │
    │     options shuffled                       │    │
    │                                            │    │
    └── llm mode ───────────────────────────┐    │    │
          │  closed-book prompt              │    │    │
          │  verbatim evidence required      │    │    │
          ▼                                  │    │    │
     validator.py six gates                  │    │    │
          │  accepted / rejected with reason │    │    │
          └──── repair, then top up ─────────┴────┴────┘
                                                 │
                                                 ▼
                                          quiz JSON
```
JSON quiz  →  web UI (answer, grade, explanations) or --out file
```

Each knowledge item carries both a `claim` (a true statement) and a `misconception` (a common wrong belief). The true/false builder flips a coin between them, which is why the true/false questions are not all "True". That detail is what makes the format useful: an employee who believes the misconception gets caught.

## Running it

A live instance runs on a Hugging Face Space: **https://areuka-quizbot.hf.space**.

Free Spaces no longer offer the Docker SDK, so `app.py` mounts a small Gradio Blocks page at
`/gradio` and serves the real FastAPI application next to it with uvicorn; the quiz UI, the JSON
API, and `/docs` are unchanged. Free Spaces are also ZeroGPU, which refuses to start without a
`@spaces.GPU` function — `app.py` defines a no-op marker, and the generator itself stays CPU-only.
`README_HF.md` is the Space's own README with the Gradio frontmatter, and `requirements.txt` is
what the Space installs. The `Dockerfile` still reads `$PORT` (default 8000) and runs the app
standalone.

`render.yaml` and `.github/workflows/keep-alive.yml` are kept for the Render path, which needs a
payment method on file; the free-tier keep-alive pings `/api/health` every 10 minutes during
06:00-22:00 WIB only, because a 24/7 ping is 744 hours in a 31-day month against Render's 750
free instance hours and an overage suspends every free service in the workspace.

```bash
pip install -e ".[dev]"

# web UI
uvicorn quizbuilder.api:app --reload
# open http://127.0.0.1:8000

# CLI
quizbuilder "Property Market updates in Jakarta" --num 8 --difficulty intermediate
quizbuilder "KPR tips for first-time buyers" --num 6 --types mcq --seed 42 --out kpr-quiz.json
quizbuilder "legal certificate SHM and HGB" --num 5 --difficulty advanced --generator llm

# tests
python -m pytest -q

# offline evaluation (no key, no network)
python scripts/eval_offline.py

# container
docker build -t quizbuilder . && docker run --rm -p 8000:8000 quizbuilder
```

FastAPI serves interactive OpenAPI documentation at `/docs`.

Editable installs locate `knowledge/`, `templates/`, and `static/` automatically. For a non-editable install or a container, set `QUIZBUILDER_ROOT` to the directory that holds those three; the Dockerfile sets it to `/app`.

`--generator` picks the path: `auto` (default) uses the LLM when a key is configured and the offline
`template` generator otherwise, `llm` forces generation and falls back if it fails, `template` composes
new questions offline, and `bank` selects curated questions. The API accepts the same field:
`{"topic": ..., "generator": "template"}`.

LLM generation is off without a key and nothing breaks: the template generator composes new questions
from the KB and `meta.generator` says `template`. To enable it, copy `.env.example` to `.env`, set `QUIZBUILDER_LLM_API_KEY`,
and leave `QUIZBUILDER_LLM_BASE_URL` pointing at the Gemini OpenAI-compatible endpoint. The loader in
`llm.py` reads that file, so no `python-dotenv` dependency is needed and real environment variables
still win.

The UI picks this up automatically. Every question carries a badge with the generator, the template
name (when one was used), and the `source_id` it was grounded in. The status line reports how many
questions were composed, topped up, and rejected.

## API

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/` | Quiz UI |
| `GET` | `/api/health` | KB size, topic count, LLM state |
| `GET` | `/api/topics` | Every topic tag in the KB |
| `POST` | `/api/quizzes` | Generate a quiz |

```bash
curl -X POST http://127.0.0.1:8000/api/quizzes \
  -H "Content-Type: application/json" \
  -d '{"topic":"top skills of a property agent in 2025","num_questions":5,"difficulty":"advanced"}'
```

One question from a response (abridged). `source_id` and `evidence` are the audit trail the validator checked:

```json
{
  "type": "mcq",
  "prompt": "Before approving a KPR, what monthly installment share keeps a borrower safest?",
  "options": ["About half of take-home pay", "Around three in ten of monthly income",
              "Up to four fifths of monthly income", "One tenth of monthly income"],
  "answer_index": 1,
  "difficulty": "intermediate",
  "topics": ["kpr", "affordability"],
  "generator": "llm",
  "source_id": "kpr-dti",
  "evidence": "Most lenders treat roughly 30% of monthly income as the safe ceiling for a KPR installment."
}
```

## The knowledge base

`knowledge/property_kb.json` is the whole product. 39 items, 53 topic tags, covering:

- **KPR**: BI checking / SLIK OJK, debt-to-income, tenor, fixed vs floating and when it ends, provisi, appraisal, early repayment penalty, source of down payment
- **Legal**: SHM vs HGB vs PPJB, AJB and the PPAT requirement, BPHTB and its regional threshold, PBB, name mismatch on the certificate, the cash-due-at-signing checklist
- **Agent skills**: data-literate pricing, listing quality, lead qualification, negotiation, defect disclosure, CRM, commission structure
- **Market**: central Jakarta supply, transport-corridor premium, price per square metre, VAT on developer sales, rumah subsidi and FLPP, location vs size
- **Investment and rental**: gross yield vs cap rate, liquidity, leverage, deposits, renewal, utilities and maintenance fee

Wording is deliberately hedged where rules vary by region or change yearly ("usually", "most lenders", "typically"). Where a number appears, it is a rule of thumb, not a citation, and the item's explanation says so.

## Safety and security

- **No secrets in the repo.** The Gemini key is read from `.env` or environment variables; `.env` is gitignored, and `.env.example` contains only empty placeholders.
- **Model output is not trusted.** Every LLM draft passes the validator before it is serialized; rejected drafts never reach the quiz JSON.
- **No HTML injection.** The UI writes quiz text with `textContent`, never `innerHTML`, so model or topic text cannot become markup.
- **Fail closed.** If the model fails or all drafts are rejected, the response is a bank quiz with `fallback_reason` in `meta`, not an unverified answer.

## What went wrong while building it

These are the parts I would want a reviewer to know, because they are the parts that took the time.

**1. The first generator ignored its own difficulty filter.** `generate_quiz` filtered the ranked results by difficulty, then the "top up from the KB" fallback appended items without checking difficulty, so a request for 4 advanced questions could return 2 advanced and 2 basic. The test `test_difficulty_filter_is_respected` caught it. Fix: the fallback loop skips items at the wrong difficulty first, and only relaxes to any difficulty if the filter cannot fill the request at all.

**2. The knowledge base path was computed from the wrong parent.** `Path(__file__).parents[3]` pointed one directory too high, so the API worked in the repo but crashed when installed (`pip install -e .`). `parents[2]` is correct: `src/quizbuilder/service.py` → `src/quizbuilder` → `src` → project root.

**3. `TestClient` broke on this machine for a reason that was not my code.** Starlette 0.36 constructs `httpx.Client(app=...)`, and httpx 0.28 removed that argument, so the test suite failed with a `TypeError` inside the library. I rewrote the API tests to drive the app through `httpx.ASGITransport`, which works on both old and new httpx. That is also why `tests/` has an `api_call` helper instead of the usual `TestClient` fixture — it is a compatibility shim, not a preference.

**4. The topic chip list exposes every tag, and that is too many.** 53 chips is noise in the UI. If I had more time I would show the ~10 most used tags and put the rest behind a "more" toggle. It stays as-is because the chips are the fastest way to see what the KB actually covers, and the evaluator can see that coverage at a glance.

**5. `.env` was never loaded.** The first version read `os.environ` only. I created `.env`, restarted nothing, and saw `llm_available: False` with no error anywhere. The fix is a 12-line loader in `llm.py` that populates `os.environ` from the project root without overriding real environment variables. That is why there is no `python-dotenv` dependency.

**6. The model name I picked was unavailable, and the code hid it.** `gemini-3.8-flash` returned `503 UNAVAILABLE: high demand` and my client swallowed it, because the `try/except` in `llm.py` returns `None` on every network error. I only found the real reason by writing a throwaway script that printed the raw HTTP error. `gemini-3.5-flash-lite` answers in under a second. Lesson: a swallowed exception is fine in production and useless on the first run, so the debug path should have been the first thing I wrote.

**7. The test suite started calling the real API.** When I added `--generator auto`, the tests that previously ran offline began hitting Gemini whenever a key existed in `.env`, which made them slow and non-deterministic. `tests/conftest.py` now forces `llm.llm_available` to `False` for every test, and the LLM path is covered by fakes. If you ever see `llm_questions` in a test fixture, the fixture leaked.

**8. The validator rejected two things I did not expect.** Documented below — both are correct rejections and both were found on real output, not on synthetic input.

**9. `_grounding` could starve the model, and later did not top up.** Two related failures:

- Filtering retrieval by difficulty before building the grounding set left one advanced legal item for "legal certificate SHM and HGB", so the model wrote the same question twice and got rejected as a duplicate source. `_grounding()` now keeps the strict subset only when it has at least `max(3, n // 2)` items, then pads with the rest.
- "Banking in Indonesia" matched no item at all, because the KB speaks `kpr`, `mortgage`, `credit` while the topic says `banking`. `_grounding()` had no top-up at all, so the model was asked for eight questions from two facts. Two fixes: a small domain synonym map in `retrieval.py` (`banking → bank, kpr, mortgage, credit, loan`, and a dozen more), and a minimum grounding size of `max(6, num_questions)` that tops up from the rest of the KB. The same topic now produces 8 of 8 LLM questions. `tests/test_validator.py::test_thin_topic_gets_enough_grounding` locks it in.

**10. The explanation paragraph was rendered in the question-number column.** The question card is a CSS grid (`72px 1fr`), and `gradeQuiz` appended the explanation to the card itself rather than to the `.q-body` child. It therefore fell into the narrow index column and wrapped to one or two words per line. The fix appends to `.q-body`, and `grid-column: 2` in the CSS is now belt and braces rather than a workaround.

**11. The "all of the above" guard could never fire.** It required all four options to have the same length *and* the first option to be exactly "all of the above", so a draft with "None of the above" sailed through. The review pass replaced it with a case-insensitive banned-option list, tightened the schema to exactly four options, and raised the evidence floor to eight words. Three tests cover the new rejections.

**12. The offline mode was a selector, not a generator.** The first version's `bank` mode reused the curated question verbatim, so a reviewer without an API key saw a quiz selector rather than a quiz generator. The fix is a `template` mode that composes new prompts from the same facts: a true statement against three misconceptions, an odd-one-out misconception question, and a fill-in-the-blank over domain terms. The curated bank remains the fallback when a template cannot be grounded, and `auto` now falls back to `template`, not `bank`. `tests/test_quizbuilder.py::test_template_mode_composes_new_questions` locks the answer to the source item.

## What the validator actually rejected

These come from real runs against `gemini-3.5-flash-lite`, not synthetic test data. `tests/test_validator.py` covers each failure mode with a fake client so the suite runs offline.

**Example 1 — `legal-bphtb-calc: verbatim copy of curated question (100% overlap)`.** I asked for six questions on "KPR fees and installments" and the model regenerated the KB question unchanged. It is a perfectly good question, but it is the bank's question, not a generated one, and shipping it would be a quiet admission that the LLM added nothing. The `check_not_a_duplicate` check rejects anything whose prompt shares more than 85% of its content words with the source item's question.

**Example 2 — `invest-rental-yield: distractor as grounded as the answer (property price divided by annual rent)`.** The model inverted the yield formula as a distractor. The validator rejected it because the wrong option shares as much of the source wording as the correct one — which is exactly the distractor that leaves an employee unsure whether they learned the formula or its opposite. `check_single_best_answer` rejects when a distractor's content words overlap the source answer/explanation as much as the correct option's.

**Counts, across four topics on one run (after the `_grounding` fix below):**

| Topic | Requested | LLM | Bank top-up | Rejected |
| --- | --- | --- | --- | --- |
| Top skills of a property agent in 2025 | 5 | 5 | 0 | 0 |
| Property market updates in Jakarta | 5 | 5 | 0 | 0 |
| KPR fees and installments | 6 | 6 | 0 | 0 |
| Legal certificate SHM and HGB | 5 | 5 | 0 | 3 |

The legal-certificate row went from **2 LLM + 3 bank top-up to 5 LLM + 0 top-up**, and the reason is worth
being precise about because it is the kind of bug only closed-book generation produces.

With `difficulty=advanced`, `_select` filtered the retrieval results to matching items before building
the grounding set. For that topic the retrieval found exactly one advanced legal item (`legal-ajb`), so
the model was handed **one** fact and asked for five questions. It produced one question, was asked
again in the repair round, produced the same one, and was rejected as a duplicate source. The quiz
then topped up from the bank. Nothing in the metadata flagged the root cause: `llm_questions: 2` looked
like the model being fussy when the real problem was that I had starved it.

Fix in `_grounding()`: difficulty is a preference, not a filter. Keep the strict subset only when it
contains at least `max(3, n // 2)` items; otherwise prepend the strict items and continue with the rest
of the retrieved results so the model always has enough material to write five distinct questions.

## What I would do next

- **Answer-level telemetry**: which items employees get wrong most often is the only honest signal for improving the KB. Right now the KB is edited on judgement alone.
- **More items per topic**: 39 items is enough to show the mechanism, not enough for a weekly internal quiz habit. A content budget of ~10 items per topic tag would make repeats unlikely.
- **A rubric-based judge**: the offline eval now covers the template path over 12 topics. The next step is an LLM judge for pedagogical quality and a random-topic sweep over the whole KB.
- **Indonesian delivery**: the generator can already write in English. The internal audience is Indonesian, so the next prompt should force Indonesian for questions while keeping options consistent.

## Key prompts used

Pasted as text, per the brief's instruction that screenshots and links cannot be read.

**Prompt 1 — choose the option and the architecture**

```
We are doing Option C for the 99 Group AI Aptitude Challenge: "Create an automated quiz
generation system that generates a quiz for 99 Group employees on property industry
knowledge based on any topic as the input."

Constraints:
- The evaluator can only open a public GitHub repo and read the text boxes. So the repo
  must run with a single install command, have tests, and a README that explains the design.
- No paid API is guaranteed. The system must produce grounded quizzes with zero network.
- Hallucinated Indonesian property facts (tax rates, title types, yield formulas) are worse
  than no quiz, because employees would learn the wrong thing.

Design the architecture. Should the LLM generate questions or only reword them? What is the
minimum knowledge base that covers the five likely topic areas (KPR, legal, agent skills,
market, investment/rental)? Give me the module layout and the retrieval strategy, and list
the failure modes I should test for.
```

**Prompt 2 — write the knowledge base**

```
Write a curated knowledge base for Indonesian property-industry quizzes, as JSON.

Schema per item: id, topics[], difficulty (basic|intermediate|advanced), question, answer,
distractors[3], explanation, claim, misconception.

Rules:
- These are for internal employee training, so every item must teach a real check or rule,
  not trivia.
- Where a rule varies by region or changes yearly, hedge it ("usually", "most lenders").
  Never state an exact tax rate or bank rate as if it were universal.
- `claim` is a true statement in one sentence. `misconception` is the common belief that is
  wrong. Both must be independently understandable.
- Cover: KPR mechanics, legal titles and fees, agent skills in 2025, Jakarta market
  structure, investment and rental.

Produce ~40 items, weighted toward basic and intermediate.
```

**Prompt 3 — the distractor rule**

```
For each knowledge item, the three distractors must be plausible to someone who has not done
the reading, and wrong for a specific reason, not obviously silly. Rewrite any distractor
that is a joke answer or that is merely the negation of the answer. Then check: could an
employee who half-remembers the explanation pick the distractor and feel cheated?
```

**Prompt 4 — review pass on my own code**

```
Review this quiz generator for correctness, in the voice of a blunt senior engineer.
Focus on: (1) whether the difficulty filter can be bypassed by the top-up fallback;
(2) whether the LLM path can ever change an answer index; (3) whether a quiz can repeat an
item; (4) whether the KB path resolves correctly when installed as a package rather than run
from the repo. Point at the exact lines. Do not praise the code.
```

**Prompt 5 — the README's "what went wrong" section**

```
Write the "what went wrong" section of this README from the actual git history and test
runs, not from imagination. Include the difficulty-filter bug, the parents[3] path bug,
the starlette/httpx TestClient incompatibility, and be explicit about which code path is
untested (the LLM rewriter had no API key). No marketing tone.
```

**Prompt 6 — make the LLM output prove itself**

```
We are adding closed-book LLM generation to the quiz builder. The model receives only retrieved
knowledge items as context and must return questions as JSON.

Design the validator that runs between the model and the quiz. Requirements:
- It must be possible to reject a question whose evidence is not a verbatim substring of the
  source item, because that is the only mechanical proof that no fact was invented.
- Any number in the prompt, options, or explanation must already exist in the source item.
  Normalise 30%, 30 %, and 30.0 to one token, and count a percentage sign in every option as a
  failure rather than a question.
- Reject a distractor that shares as much source vocabulary as the correct option.
- Reject a question that copies the source item's own question, since that is the bank, not a
  generation.
- Difficulty must be inherited from the source item, never from the model.
- Distinguish "nothing matched the topic" (retrieval) from "the model could not write it" (LLM),
  so the fix differs.

Give me the validator with one function per check and a rejection reason string I can show in
the UI and the README.
```

## Layout

```
section2-quiz-builder/
├── knowledge/property_kb.json      # 39 curated items — the product
├── src/quizbuilder/
│   ├── models.py                   # pydantic v2 schemas
│   ├── retrieval.py                # TF-IDF retriever, no dependencies
│   ├── generator.py                # template + bank + closed-book LLM + top-up
│   ├── templates.py                # statement, odd-one-out, cloze composers
│   ├── validator.py                # six gates the LLM must pass
│   ├── llm.py                      # closed-book prompt, .env loader, graceful failure
│   ├── service.py                  # the facade both front ends use
│   ├── paths.py                    # asset resolution (editable install or QUIZBUILDER_ROOT)
│   ├── api.py                      # FastAPI + Jinja UI
│   └── cli.py                      # same service, terminal output
├── static/                         # app.js, styles.css
├── templates/index.html
├── eval/                           # 12-topic eval set + results.json
├── scripts/eval_offline.py         # no-network eval harness
├── tests/                          # 32 tests, no network
│   ├── conftest.py                 # forces llm_available = False
│   ├── test_quizbuilder.py
│   └── test_validator.py           # rejection rules, fake LLM
├── .github/workflows/ci.yml        # pytest + eval on 3.10 and 3.12
├── Dockerfile
├── samples/llm-quiz.json           # real Gemini output, all 5 accepted
└── docs/                           # screenshots
```

## Tests

```
$ python -m pytest -q
................................                                         [100%]
32 passed
```

They cover: KB integrity (unique ids, ≥3 distractors, no option collisions), retrieval routing for KPR and legal queries, quiz shape and grounding, seed reproducibility, the difficulty filter, true/false option shape, unknown-topic fallback, template composition and answer correctness, the curated-bank fallback, the API endpoints, validation rejection, the service stats, the six validator gates, the exact-four-option schema, banned generic options, the minimum evidence length, and the LLM repair/top-up path with a fake client.

No test calls the network. `tests/conftest.py` forces the LLM off so the suite is deterministic; the live path is exercised by hand and captured in `samples/llm-quiz.json`.

## Offline evaluation

`scripts/eval_offline.py` runs the deterministic `template` path over 12 fixed topics (no key, no network) and writes `eval/results.json`. CI runs it with `--check`, which fails the build if any metric drops below its threshold.

| Metric | Result | Threshold |
| --- | --- | --- |
| Quizzes with the requested count | 12/12 (1.000) | 1.000 |
| Questions grounded in a KB item | 96/96 (1.000) | 1.000 |
| Unique source per question | 96/96 (1.000) | 1.000 |
| Valid 4-option MCQs and binary true/false | 96/96 (1.000) | 1.000 |
| Template answer matches source claim, misconception, or term | 52/52 (1.000) | 1.000 |
| True/false answer matches claim or misconception | 44/44 (1.000) | 1.000 |
| Same seed produces the same quiz | 12/12 (1.000) | 1.000 |
| Retrieval hit@5 (expected topic tag) | 12/12 (1.000) | 0.900 |
| Difficulty precision (`basic` request) | 48/48 (1.000) | 0.750 |

Template mix across the 96 questions: 35 statement, 11 odd-one-out, 6 cloze, 44 true/false.

Topics: KPR for first-time buyers, SHM/HGB certificates, agent skills 2025, Jakarta market, rental yield, BPHTB/PBB, fixed vs floating KPR, new-launch apartments, lead qualification, transport corridors, rumah subsidi/FLPP, and "banking in Indonesia" (the synonym-map case).

**What this measures, and what it does not.** The eval set is tag-anchored: it checks routing, quiz integrity, template answer correctness, true/false correctness, and determinism, not whether every question is pedagogically good. Answer quality on the LLM path is covered by the committed Gemini sample and the rejection examples above; a rubric-based LLM judge is future work.

## License

MIT. See [LICENSE](LICENSE).
