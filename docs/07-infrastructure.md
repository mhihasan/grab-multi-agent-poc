# 07 — Infrastructure

Everything needed to run the system locally. No Kubernetes. No cloud.

## Stack

| Component | How it runs |
|---|---|
| Orchestrator | `docker-compose` service (or `uv run uvicorn` locally) |
| Classifier | `docker-compose` service |
| Memory | `docker-compose` service |
| Verifier | `docker-compose` service |
| Redis | `docker-compose` sidecar (redis:7) |
| SQLite | File on disk (`runs.db`), no container needed |
| Postgres | Optional `docker-compose` sidecar — use by setting `STORAGE_DSN=postgresql://...` |
| Jaeger | `docker-compose` sidecar — OTel UI at http://localhost:16686 |

## `docker-compose.yml`

```yaml
services:
  orchestrator:
    build: ./orchestrator
    ports: ["8000:8000"]
    env_file: .env
    environment:
      CLASSIFIER_URL: http://classifier:8000
      MEMORY_URL: http://memory:8000
      VERIFIER_URL: http://verifier:8000
      REDIS_URL: redis://redis:6379/0
      STORAGE_DSN: sqlite:///./data/runs.db
      OTEL_EXPORTER_OTLP_ENDPOINT: http://jaeger:4317
    volumes:
      - ./data:/app/data
    depends_on: [redis, jaeger]

  classifier:
    build: ./services/classifier
    env_file: .env
    environment:
      API_KEY: ${API_KEY}

  memory:
    build: ./services/memory
    env_file: .env
    volumes:
      - ./data/chroma:/app/chroma

  verifier:
    build: ./services/verifier
    env_file: .env

  redis:
    image: redis:7-alpine
    volumes: ["redis-data:/data"]

  postgres:
    image: postgres:16-alpine
    profiles: ["postgres"]           # opt-in: docker compose --profile postgres up
    environment:
      POSTGRES_USER: app
      POSTGRES_PASSWORD: app
      POSTGRES_DB: app
    volumes: ["pg-data:/var/lib/postgresql/data"]

  jaeger:
    image: jaegertracing/all-in-one:1.57
    ports:
      - "16686:16686"   # Jaeger UI
      - "4317:4317"     # OTLP gRPC

volumes:
  redis-data:
  pg-data:
```

## `.env` (required, not committed)

```
OPENAI_API_KEY=sk-...
API_KEY=local-dev-key
```

Copy `.env.example` to `.env` and fill in `OPENAI_API_KEY`.

## Makefile

```makefile
.PHONY: install up down eval lint typecheck fmt

install:
    uv sync --all-extras

up:
    docker compose up --build

down:
    docker compose down

eval:
    uv run pytest eval/ -v

eval-fast:
    uv run pytest eval/ -m "not e2e" -v

lint:
    uv run ruff check .

fmt:
    uv run ruff format .

typecheck:
    uv run mypy orchestrator
```

## Dockerfiles

All services share a base pattern:

```dockerfile
FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN pip install uv && uv sync --no-dev
COPY . .
EXPOSE 8000
CMD ["uv", "run", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
```

Each service has its own `pyproject.toml` declaring only its dependencies.

## OTel Trace Hierarchy

When Jaeger is running, open http://localhost:16686 and search for service `orchestrator`:

```
chat (orchestrator)
├── middleware.input_guardrails
├── classify  → classifier service
│   └── llm.openai.chat
├── agent.data_agent
│   ├── llm.openai.chat
│   ├── tool.fake_schema_lookup
│   ├── tool.fake_trino_query
│   └── llm.openai.chat
├── agent.code_search_agent
│   ├── ...
├── agent.oncall_agent
│   ├── ...
├── agent.summarizer
│   └── llm.openai.chat
├── verify  → verifier service
│   └── llm.openai.chat
└── store.persist
```

## Prometheus Metrics

Available at `http://localhost:8000/metrics`:

| Metric | Type | Labels |
|---|---|---|
| `chat_requests_total` | counter | `tenant`, `status` |
| `chat_duration_seconds` | histogram | — |
| `llm_tokens_total` | counter | `model`, `agent` |
| `llm_cost_usd_total` | counter | `tenant` |
| `circuit_breaker_state` | gauge | `service` |
| `tool_calls_total` | counter | `tool`, `ok` |
| `budget_exceeded_total` | counter | `kind` |

## Data Directory

```
data/
├── runs.db       ← SQLite run history (auto-created)
└── chroma/       ← chromadb vector store (auto-created by memory service)
```

Mount this directory as a Docker volume (already wired in `docker-compose.yml`) so data survives container restarts. `make down` does NOT wipe it; `make down -v` does.
