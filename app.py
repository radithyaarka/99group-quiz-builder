"""Run the quiz builder on a Hugging Face Gradio Space.

The Space runtime only offers the `gradio` SDK on the free plan, so a small
Gradio Blocks app is mounted at /gradio and the real product stays the FastAPI
app at / (quiz UI, /api/quizzes, /docs).

Three runtime details this file exists to handle, each found by deploying:

- Free Spaces run on ZeroGPU, which refuses to start unless the module defines
  at least one `@spaces.GPU` function. The quiz generator is CPU-only, so the
  GPU function is a no-op startup marker; nothing in the request path calls it.
- Hugging Face routes public traffic to port 7860, and its Node SSR server can
  already hold that port, so the Space sets `GRADIO_SSR_MODE=false`.
- The runtime does not set `GRADIO_SERVER_PORT`; 7860 is the default it expects.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))
os.environ.setdefault("QUIZBUILDER_ROOT", str(ROOT))

import gradio as gr  # noqa: E402
import spaces  # noqa: E402
import uvicorn  # noqa: E402

from quizbuilder.api import app as fastapi_app  # noqa: E402


@spaces.GPU(duration=1)
def _gpu_handshake() -> str:
    """Startup marker for the ZeroGPU runtime. Never called by a request."""
    return "ok"


with gr.Blocks(title="99 Group Quiz Builder") as landing:
    gr.Markdown(
        "# 99 Group Quiz Builder\n\n"
        "The quiz generator is a FastAPI app. Open [/](/) for the quiz UI, "
        "[/docs](/docs) for the OpenAPI schema, or [/api/health](/api/health) for status."
    )

app = gr.mount_gradio_app(fastapi_app, landing, path="/gradio")


def main() -> None:
    port = int(os.environ.get("GRADIO_SERVER_PORT") or 7860)
    print(f"quizbuilder: serving on port {port}", flush=True)
    uvicorn.run(app, host="0.0.0.0", port=port)


if __name__ == "__main__":
    main()
