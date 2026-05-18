install:
	uv sync --all-extras

test:
	uv run pytest tests/ -m "not infra and not e2e"

test-unit:
	uv run pytest tests/ -m "not infra and not e2e" -v

test-infra:
	uv run pytest tests/ -m infra -v

lint:
	uv run ruff check .

fmt:
	uv run ruff format .

typecheck:
	uv run mypy orchestrator
