FROM python:3.12-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

COPY pyproject.toml alembic.ini ./
COPY src ./src
COPY migrations ./migrations
COPY platform_tests ./platform_tests

RUN pip install --no-cache-dir .

CMD ["python", "-m", "grpc_platform.cli", "accounts"]
