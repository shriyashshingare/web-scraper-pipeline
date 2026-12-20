.PHONY: install test lint run docker
install:
	pip install -e ".[dev]"
test:
	pytest -q
lint:
	ruff check src tests
docker:
	docker build -t 08-web-scraper-pipeline .
