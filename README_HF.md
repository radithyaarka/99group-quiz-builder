---
title: 99 Group Quiz Builder
emoji: 🏠
colorFrom: indigo
colorTo: purple
sdk: gradio
sdk_version: 6.33.0
app_file: app.py
pinned: false
---

# 99 Group Quiz Builder

A grounded quiz generator for 99 Group employees. Give it a topic, get a quiz on Indonesian
property-industry knowledge, with every question traceable to a curated knowledge item.

- **Live app**: https://areuka-quizbot.hf.space
- **API docs**: https://areuka-quizbot.hf.space/docs
- **Health**: https://areuka-quizbot.hf.space/api/health reports KB size and whether the LLM path is configured

## Why this Space runs Gradio

The product is a FastAPI app served at `/`. Hugging Face Spaces only offers the Gradio SDK on
the free plan, so `app.py` mounts a small Gradio landing page at `/gradio` and serves the real
FastAPI application next to it with uvicorn. The quiz UI, the JSON API, and `/docs` are the same
ones the Dockerfile and the local `uvicorn quizbuilder.api:app` command serve.

Three runtime details had to be handled, and each one failed loudly first:

1. Free Spaces are ZeroGPU, and the runtime refuses to start with `No @spaces.GPU function
   detected during startup`. `app.py` defines a no-op `@spaces.GPU` marker; the generator itself
   is CPU-only and never calls it.
2. Traffic is routed to port 7860, but Hugging Face's Node SSR server can already own it. The
   Space sets `GRADIO_SSR_MODE=false` as a variable.
3. `GRADIO_SERVER_PORT` is not injected, so the app falls back to 7860 explicitly.

## LLM

Generation is closed-book: the model may only use retrieved knowledge items, and every draft
passes six validator gates before it reaches a quiz. With no key configured the app still
produces grounded quizzes using the deterministic template generator, so the Space is never
broken. Set these as Space secrets to enable the LLM path:

```
QUIZBUILDER_LLM_API_KEY=<your Gemini key>
QUIZBUILDER_LLM_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai/
QUIZBUILDER_LLM_MODEL=gemini-3.5-flash-lite
```

## Source

Full design, tests, evaluation, and the list of things that went wrong:
https://github.com/radithyaarka/99group-quiz-builder
