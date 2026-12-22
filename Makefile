.PHONY: setup up down test replay metrics digest logs

setup: up
	@sleep 2 && curl -sf http://localhost:8000/health || true

up:
	docker compose up -d --build

down:
	docker compose down

test:
	@if [ -x .venv/bin/python ]; then .venv/bin/python -m pytest tests/ -v; \
	else python3 -m pytest tests/ -v; fi

replay:
	python3 scripts/replay.py $(ARGS)

metrics:
	@if [ -x .venv/bin/python ]; then .venv/bin/python scripts/metrics.py; \
	else python3 scripts/metrics.py; fi

digest:
	@if [ -x .venv/bin/python ]; then .venv/bin/python scripts/digest.py $(ARGS); \
	else python3 scripts/digest.py $(ARGS); fi

logs:
	docker compose logs -f app
