FROM python:3.12-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
RUN useradd --create-home appuser
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir .
USER appuser
ENTRYPOINT ["08-web-scraper-pipeline"]
CMD ["--help"]
