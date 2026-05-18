# Task Conventions

Every task file follows the same shape. Each task is **independently executable**, **test-driven**, and **verifiable without running the next task**.

---

## Template

```markdown
# TASK-NN — <short title>

**Status:** pending | in_progress | done
**Depends on:** TASK-MM (or "none")
**Parallel-safe with:** TASK-XX, TASK-YY (or "none")
**Estimated effort:** S | M | L
**Skill:** `superpowers:test-driven-development` — invoke before writing any implementation code

## Goal
One paragraph. What capability does this add to the system?

## Why this is its own task
Why this is its own commit/PR, not folded into the next thing.

## TDD cycles (one per bullet — red → green → next)

### Cycle N
\`\`\`
tests/<path>/test_<thing>.py::<test_function_name>
\`\`\`
\`\`\`python
# Full test code applying all six pytest-expert rules
\`\`\`
**Minimal code to pass:** <what to write / what file to create>

## Files to create
<list of file paths>

## Verification
<commands>

## Done when
- [ ] All N TDD cycles pass.
- [ ] No new lint/type errors.
- [ ] No code beyond what the tests required.
```

---

## The six pytest-expert rules (non-negotiable)

| # | Rule | Summary |
|---|------|---------|
| 1 | **Naming** | `test_<verb>_<expectation>_<scenario>` |
| 2 | **BDD docstring** | Given/When/Then with business reason — not a name restatement |
| 3 | **No magic values** | Named constants; `pytest.approx()` for floats |
| 4 | **Self-contained** | No order dependency; `yield` fixture cleanup |
| 5 | **Test features, not internals** | Public API only; no private method calls |
| 6 | **Mock external boundaries only** | Never mock internal `orchestrator/` modules |

All six rules apply to every test in every task. A violation is a defect.

---

## TDD cadence

For each cycle:

1. **Copy the test code** from the task file into the appropriate test file.
2. **Run it.** Confirm it fails for the *expected reason* (import error is ok if the module doesn't exist yet).
3. **Write the minimal implementation** to make it pass — only what that test requires.
4. **Run it again.** Confirm green.
5. **Run `make lint` and `make typecheck`.** Fix any issues.
6. Move to the next cycle.

Do not write multiple tests then multiple implementations. One at a time.

---

## Skill usage

Before writing any implementation code for a task, invoke:
```
superpowers:test-driven-development
```

This enforces the red→green cadence and prevents "write all the code first" drift.

---

## Dependency management — uv only

```bash
uv sync --all-extras      # install all deps (dev + test + cli groups)
uv run pytest tests/ -v   # run tests inside the managed venv
uv run ruff check .        # lint
uv run mypy orchestrator   # type-check
uv add <package>           # add a runtime dep
uv add --dev <package>     # add a dev/test dep
```

Never use `pip install` or `python -m venv` directly.

---

## Test types

| Type | Tool | Marker | When |
|------|------|--------|------|
| Unit | pytest | (none) | Pure Python, no containers |
| In-process integration | pytest + httpx ASGITransport | (none) | FastAPI route → handler |
| Container integration | pytest + testcontainers | `@pytest.mark.infra` | Real redis/postgres/chroma |
| Compose smoke | pytest | `@pytest.mark.infra` | Full stack up |
| E2E | pytest | `@pytest.mark.e2e` | Real OpenAI |
| Adversarial | pytest | `@pytest.mark.adversarial` | Injection, PII, malformed LLM |
| Resilience | pytest | `@pytest.mark.resilience` | Fault injection |

Run unit tests only: `make test`
Run infra tests: `make test-infra`
Run all: `make eval-full` (requires `OPENAI_API_KEY`)

---

## Stub LLM

For deterministic tests, set `LLM_BACKEND=stub`. The `StubLLMClient` (TASK-02) returns canned responses keyed on a prompt fingerprint. Register responses with `stub.register(fingerprint, text=...)` before running. Real-OpenAI tests are skipped unless `OPENAI_API_KEY` is set.

---

## Infra tasks are tested too

A docker-compose service is "tested" by a smoke test that fails until the service exists:

- **Config check:** `docker compose config --services` includes the expected name.
- **Health reachable:** `curl --fail http://localhost:PORT/health` after `compose up`.
- **Wiring correct:** dependent service can reach this one.

These tests live in `tests/infra/` and are tagged `@pytest.mark.infra`.
