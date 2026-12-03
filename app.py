"""Run the quiz builder on a Hugging Face Gradio Space.

The Space runtime expects the `gradio` SDK, so a small Gradio Blocks app is
mounted at /gradio and the real product stays the FastAPI app at /. Both are
served by uvicorn on the port the runtime exposes.

Hugging Face sets GRADIO_SERVER_PORT (7860 by default); local runs fall back
to 8000 so the usual `uvicorn quizbuilder.api:app` path is unchanged.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))
os.environ.setdefault("QUIZBUILDER_ROOT", str(ROOT))

import gradio as gr  # noqa: E402
import uvicorn  # noqa: E402

from quizbuilder.api import app as fastapi_app  # noqa: E402

with gr.Blocks(title="99 Group Quiz Builder") as landing:
    gr.Markdown(
        "# 99 Group Quiz Builder\n\n"
        "The quiz generator is a FastAPI app. Open [/](/) for the UI, "
        "[/docs](/docs) for the OpenAPI schema, or [/api/health](/api/health) for status."
    )

app = gr.mount_gradio_app(fastapi_app, landing, path="/gradio")


def main() -> None:
    port = int(os.environ.get("PORT") or os.environ.get("GRADIO_SERVER_PORT") or 8000)
    uvicorn.run(app, host="0.0.0.0", port=port)


if __name__ == "__main__":
    main()
