# TASK-11 — 5 specialist agents

**Status:** pending
**Depends on:** TASK-07, TASK-09
**Parallel-safe with:** none (small, fast)
**Estimated effort:** M

> **TDD execution:** Use `superpowers:test-driven-development` skill before writing any implementation code.

## Goal
Five concrete agent configurations: system prompt, tool allowlist, budgets, output schema. Each is an instance of `AgentLoop` from TASK-07.

The summarizer is *deliberately* asymmetric: no normal tools (only `cite_agent`), structured output, post-validated by both citation guard and verifier service.

## Why this is its own task
The architectural lesson is that specialists differ only in *configuration*, not code. Five configs proving that lesson empirically is worth its own commit.

## Test First
Per-agent config sanity (no LLM, just config inspection):
- `tests/agents/test_configs.py::test_data_agent_has_expected_tool_allowlist` — allowlist == `{fake_trino_query, fake_schema_lookup, memory_retrieve}`.
- `tests/agents/test_configs.py::test_code_search_agent_has_expected_tool_allowlist` — `{fake_gitlab_grep, fake_lineage, fake_schema_lookup, memory_retrieve}`.
- `tests/agents/test_configs.py::test_oncall_agent_has_expected_tool_allowlist` — `{fake_incidents, memory_retrieve}`.
- `tests/agents/test_configs.py::test_enhancement_agent_has_expected_tool_allowlist_including_dangerous_propose_mr` — `{fake_schema_lookup, fake_lineage, fake_gitlab_grep}` plus a (still-stubbed) `propose_mr` tool flagged `risk="dangerous"`.
- `tests/agents/test_configs.py::test_summarizer_has_only_cite_agent_in_allowlist` — only `{cite_agent}`.
- `tests/agents/test_configs.py::test_every_agent_has_non_none_budgets` — every agent has non-None `AgentBudgets`.

Per-agent behaviour (stub LLM scripted to drive each agent through a representative path):
- `tests/agents/test_data_agent.py::test_records_schema_lookup_then_trino_query_observations_in_trace` — stub LLM script: `schema_lookup → trino_query → final`. Assert observations in trace.
- `tests/agents/test_code_search_agent.py::test_records_lineage_and_grep_observations_in_trace`.
- `tests/agents/test_oncall_agent.py::test_records_incident_search_observation_in_trace`.
- `tests/agents/test_enhancement_agent.py::test_returns_output_valid_against_enhancement_schema` — final response validates against `EnhancementOutput` Pydantic model.
- `tests/agents/test_enhancement_agent.py::test_returns_error_observation_when_propose_mr_lacks_approval` — risk=dangerous tool gated.
- `tests/agents/test_summarizer.py::test_returns_citations_and_final_answer_given_synthetic_agent_traces` — given two synthetic agent traces, output JSON has `citations: [{agent, claim}, ...]` and `final_answer`.
- `tests/agents/test_summarizer.py::test_output_guardrail_blocks_when_claim_is_not_in_any_agent_trace` — summarizer output with a claim not in any prior agent → output guardrail blocks.

## Implementation
- `orchestrator/app/agents.py` — `AGENTS: dict[AgentName, AgentLoop]` built at import time by composing `AgentLoop` with each config.
- `orchestrator/app/agents/prompts/` — one `.txt` per agent. The summarizer's prompt instructs strict JSON output of `SummarizerOutput`.
- `orchestrator/app/agents/schemas.py` — `EnhancementOutput`, `SummarizerOutput` Pydantic models.
- `orchestrator/app/tools/propose_mr.py` — stub tool returning a fake MR URL; `risk="dangerous"`.

Each agent loads its prompt from disk so prompts can be tweaked without code edits. Prompt hash is captured per run (see TASK-12) to satisfy the "which prompt produced this answer" concern from the v1 design review.

## Verification
```bash
make test-unit
```

## Done when
- [ ] All Test First tests pass.
- [ ] No agent-specific Python logic — every agent is `AgentLoop(prompt=…, tools=…, budgets=…, output_schema=…)`.
- [ ] Summarizer's only tool is `cite_agent`.
- [ ] Prompt files are loaded at import time and their SHA-256 captured in a module-level `PROMPT_HASHES` dict.
