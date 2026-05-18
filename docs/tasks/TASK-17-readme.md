# TASK-17 — README + runbook

**Status:** pending
**Depends on:** TASK-16
**Parallel-safe with:** none
**Estimated effort:** S

> **TDD execution:** Doc tests are real tests — run `uv run pytest tests/docs/ -v` to confirm README is honest.

## Goal
Root `README.md` that a new engineer can follow zero-to-running. Plus a runbook for common operational tasks. The doc analogue of "make up".

## Why this is its own task
Docs written too early are aspirational fiction; written too late are incomplete. After TASK-16, every behaviour is real and provable.

## Test First
Doc tests are unusual but enforceable:
- `tests/docs/test_readme_commands.py::test_all_referenced_make_targets_exist_in_makefile` — every `make <target>` mentioned in README is a real target in the Makefile.
- `tests/docs/test_readme_commands.py::test_all_curl_example_bodies_parse_as_valid_chat_requests` — extract `curl ... -d '{...}'` snippets, assert JSON parses and validates against `ChatRequest`.
- `tests/docs/test_readme_commands.py::test_all_env_vars_are_documented_in_readme_or_env_example` — every env var read by any service is mentioned in README or `.env.example`.
- `tests/docs/test_readme_links.py::test_all_local_links_resolve_to_existing_files` — every `[text](path)` in README resolves to an existing file.

## Implementation
- `README.md` at repo root, sections:
  - **What this is** — one paragraph, links to `v2/DESIGN.md`.
  - **Quickstart** — install `uv` (one-liner from astral.sh/uv), `cp .env.example .env`, add `OPENAI_API_KEY`, `make up`, `uv run python -m cli "..."`.
  - **Architecture** — small diagram, link to `v2/DESIGN.md`.
  - **What's production-grade and what isn't** — the matrix from DESIGN.md, distilled.
  - **Common tasks** — change an agent prompt, add a tool, swap the LLM, switch sqlite→Postgres, deploy to a real cluster (with caveats).
  - **Observability** — Jaeger URL, what to look at; `/metrics` URL; log format.
  - **Eval** — how to run, how to add a labeled question.
  - **Failure modes** — what 429 / 503 / 400 mean; what to check.
- `docs/runbook.md` at root — *separate* from v1 `docs/`; covers on-call style steps for: breaker tripped, budget exceeded, verifier-score collapse, classifier accuracy regression.

## Verification
```bash
make test-docs
```

## Done when
- [ ] All Test First tests pass.
- [ ] README links to DESIGN.md, runbook.md, and v1 docs/.
- [ ] No broken links.
- [ ] Quickstart works on a fresh clone (manually verified).
