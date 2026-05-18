# TASK-14 — CLI client

**Status:** pending
**Depends on:** TASK-13
**Parallel-safe with:** TASK-15
**Estimated effort:** S

> **TDD execution:** Use `superpowers:test-driven-development` skill before writing any implementation code.

## Goal
A simple CLI that calls the orchestrator over HTTP and streams events to the terminal. The interactive surface for the demo.

## Why this is its own task
Easy to defer and easy to scope-creep. Carving it out keeps it small and forces the orchestrator's `/chat/stream` SSE contract to be honest.

## Test First
- `tests/cli/test_cli_args.py::test_exits_with_usage_error_when_no_question_is_provided` — `cli` with no args exits 2 with usage.
- `tests/cli/test_cli_args.py::test_sets_auto_approve_when_flag_is_passed` — `--auto-approve` sets the corresponding env on the spawned client.
- `tests/cli/test_cli_render.py::test_prints_expected_lines_when_sse_stream_is_rendered` — given a recorded SSE stream fixture, CLI prints expected lines (agent_started, agent_step counts, final answer block).
- `tests/cli/test_cli_render.py::test_prints_truncation_warning_when_response_is_truncated` — fixture with `truncated=true` → CLI prints a clear warning.
- `tests/cli/test_cli_auth.py::test_includes_bearer_token_from_env_in_request` — `CLI_API_KEY=foo` → request includes `Authorization: Bearer foo`.

## Implementation
- `cli/__init__.py`, `cli/__main__.py`.
- Uses `typer` for arg parsing, `rich` for terminal output, `httpx` (sync streaming) for SSE.
- `python -m cli "your question"` is the entrypoint. `--auto-approve`, `--verbose`, `--server URL`.
- Renders agent step counts inline; prints citations after final answer.

New deps added to `pyproject.toml` `[project.optional-dependencies].cli` group and synced with `uv sync --extra cli`: `typer>=0.15`, `rich>=14`, `httpx>=0.28`.

## Verification
```bash
uv run pytest tests/cli/ -v
uv run python -m cli "why is bookings empty today?"
# or via make:
make test-unit
```

## Done when
- [ ] All Test First tests pass.
- [ ] CLI handles SSE disconnect gracefully (clean error, exit 1).
- [ ] Pretty output is gated on TTY; pipe-friendly plain output otherwise.
