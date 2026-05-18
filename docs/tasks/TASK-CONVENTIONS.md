# Task Conventions

Every task file in this folder follows the same shape. The point: each task is **independently executable**, **test-driven**, and **verifiable without running the next task**.

## Template

```markdown
# TASK-NN — <short title>

**Status:** pending | in_progress | done
**Depends on:** TASK-MM (or "none")
**Parallel-safe with:** TASK-XX, TASK-YY (or "none")
**Estimated effort:** S | M | L

## Goal
One paragraph. What capability does this add to the system?

## Why this is its own task
Why this is its own commit/PR, not folded into the next thing.

## Test First (write these tests; they MUST fail before any code)
- `tests/<path>/test_<thing>.py::test_<behaviour>`
- ... one bullet per test ...

## Implementation (only after the tests above are red)
- File paths, classes, functions, signatures.
- External dependencies introduced (with version pin rationale).

## Verification
- `make test-<task-tag>` runs the tests written above and passes.
- Manual smoke if applicable (e.g., `curl http://localhost:8080/health`).

## Done when
- [ ] All Test First tests pass.
- [ ] No new lint/type errors.
- [ ] CHANGELOG.md entry added (or task list updated).
- [ ] No code beyond what the tests required.
```

## Rules

1. **No production code without a failing test first.** If a task adds capability X, there must be a test that proves X is missing before the task starts. Infra tasks included — a docker-compose service is "tested" by a smoke test that fails until the service exists.

2. **One task → one commit (or one PR).** If a task is too large for that, split it.

3. **No leaking scope.** If you discover a related issue mid-task, file a new task. Do not expand the current one.

4. **Stub at boundaries.** Tasks that depend on later work get *minimal* stubs (NotImplementedError or returning sentinel values) just sufficient to satisfy import-time wiring. Real implementations land in their own tasks.

5. **Tests are the spec.** A reviewer should be able to read the Test First section and know what the task delivers.

## Test Types Used Here

| Type | Tool | When |
|---|---|---|
| Unit | pytest                 | Pure-Python functions/classes |
| Integration (in-process) | pytest + httpx ASGITransport | FastAPI route → handler chain, no network |
| Integration (service)    | pytest + testcontainers | A real container (redis, postgres, chromadb) needed |
| Contract                 | pytest + schemathesis  | OpenAPI conformance on service boundaries |
| E2E                      | pytest + docker-compose up | Full stack, real OpenAI (or stub LLM via env flag) |
| Adversarial              | pytest                 | Prompt injection, PII, malformed LLM output |
| Resilience (fault-inject)| pytest + toxiproxy or pytest-httpx | Force timeouts, 500s, slow responses |
| Smoke (infra)            | bash / make            | `curl /health` post-`compose up` |

## TDD Cadence Inside a Task

For each test bullet in **Test First**:

1. Write the test. Run it. Confirm it fails for the **expected reason** (not an import error unless the import itself is the spec).
2. Write the minimal code to make it pass.
3. Run it. Confirm green.
4. Refactor if needed. Run again. Still green.
5. Move to the next test bullet.

Do not write multiple tests then multiple implementations. One at a time.

## When a Task Touches Infra

Infra (docker-compose, Dockerfiles, Makefile targets) is tested too:

- **Compose service exists** test: `docker compose config --services` includes the expected name.
- **Health endpoint reachable** test: `curl --fail http://localhost:PORT/health` after `compose up`.
- **Wiring correct** test: dependent service can reach this one (e.g., orchestrator `/health` reports memory service as `up`).

These tests live in `tests/infra/` and are tagged `@pytest.mark.infra` so they can be skipped in unit-test runs.

## Tooling — uv everywhere

All dependency management uses `uv`. Never use `pip install` or `python -m venv` directly:

```bash
uv sync --all-extras      # install all deps (dev + test + cli groups)
uv run pytest tests/ -v   # run tests inside the managed venv
uv run ruff check .        # lint
uv run mypy orchestrator   # type-check
uv add <package>           # add a runtime dep (updates pyproject.toml + uv.lock)
uv add --dev <package>     # add a dev/test dep
```

Docker images: use `ghcr.io/astral-sh/uv:python3.12-bookworm-slim` and run `uv sync --no-dev` for production images.

## TDD skill

Before writing any implementation code for a task, invoke the `superpowers:test-driven-development` skill. The skill enforces the red→green cycle per test bullet:

1. Write the failing test.
2. Run it — confirm it fails for the expected reason.
3. Write minimal code to make it pass.
4. Run it — confirm green.
5. Commit. Move to next test.

## Stub LLM

For tests that must be deterministic, set `LLM_BACKEND=stub`. A stub LLM client lives in `orchestrator/app/llm_stub.py` (added in TASK-02 alongside contracts) and returns canned responses keyed off a prompt fingerprint. Real-OpenAI tests run only when `OPENAI_API_KEY` is set; otherwise they `skip`.
