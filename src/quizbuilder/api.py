from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.requests import Request

from .models import Quiz, QuizRequest
from .service import QuizService

BASE_DIR = Path(__file__).resolve().parents[2]
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))

app = FastAPI(title="99 Group Property Quiz Builder", version="1.0.0")
app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")
service = QuizService()


@app.get("/", response_class=HTMLResponse)
def index(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(
        request,
        "index.html",
        {"topics": service.topics(), "stats": service.stats()},
    )


@app.get("/api/health")
def health() -> dict[str, object]:
    return {"status": "ok", **service.stats()}


@app.get("/api/topics")
def topics() -> dict[str, list[str]]:
    return {"topics": service.topics()}


@app.post("/api/quizzes", response_model=Quiz)
def create_quiz(req: QuizRequest) -> Quiz:
    return service.generate(req)
