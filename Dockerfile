FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    QUIZBUILDER_ROOT=/app

WORKDIR /app

COPY pyproject.toml README.md LICENSE ./
COPY src ./src
COPY knowledge ./knowledge
COPY templates ./templates
COPY static ./static

RUN pip install --no-cache-dir .

EXPOSE 8000

CMD ["sh", "-c", "uvicorn quizbuilder.api:app --host 0.0.0.0 --port ${PORT:-8000}"]
