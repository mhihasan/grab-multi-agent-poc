# TASK-03 — Tool protocol + stub tools

**Status:** pending
**Depends on:** TASK-02
**Parallel-safe with:** TASK-04, TASK-05, TASK-06
**Estimated effort:** M

> **TDD execution:** Use `superpowers:test-driven-development` skill before writing any implementation code.

## Goal
The `Tool` protocol plus six deterministic stub tools that the AgentLoop (TASK-07) will dispatch. Tools have typed inputs (Pydantic), declared risk levels, and return validated `ToolResult`s.

## Why this is its own task
Tools are the agent's hands. If their contract is wrong, every agent is wrong. They're also pure functions of input → output, which makes them trivially testable in isolation — perfect TDD shape.

## Test First
Protocol:
- `tests/tools/test_protocol.py::test_raises_when_tool_missing_required_protocol_fields` — a class missing any of `name`, `description`, `input_schema`, `output_schema`, `risk`, `execute` cannot be registered.
- `tests/tools/test_protocol.py::test_raises_when_duplicate_tool_name_is_registered` — registering two tools with same `name` raises.
- `tests/tools/test_protocol.py::test_returns_error_tool_result_when_input_fails_schema_validation` — invoking with args that fail `input_schema` returns `ToolResult(ok=False, error=...)`, no exception.
- `tests/tools/test_protocol.py::test_returns_error_tool_result_when_execute_output_fails_schema_validation` — a tool whose `execute` returns data violating `output_schema` returns `ToolResult(ok=False, error=...)`.

Stub tools (one test per tool minimum):
- `tests/tools/test_fake_trino.py::test_returns_same_rows_when_same_sql_is_executed_twice` — same SQL twice → same result.
- `tests/tools/test_fake_trino.py::test_returns_empty_rows_when_table_is_unknown` — `SELECT * FROM does_not_exist` → empty rows, `ok=True`.
- `tests/tools/test_fake_trino.py::test_has_safe_risk_level` — `fake_trino_query.risk == "safe"`.
- `tests/tools/test_fake_schema_lookup.py::test_returns_seeded_columns_when_known_table_is_looked_up` — `bookings_fact` returns the seeded column list.
- `tests/tools/test_fake_schema_lookup.py::test_returns_error_result_when_table_is_unknown` — unknown table → `ok=False, error="table not found"`.
- `tests/tools/test_fake_lineage.py::test_returns_immediate_parents_when_depth_is_one` — `bookings_fact` depth=1 → upstream from the seeded graph.
- `tests/tools/test_fake_lineage.py::test_caps_traversal_depth_at_five_when_larger_depth_is_requested` — depth=10 silently caps at 5.
- `tests/tools/test_fake_incidents.py::test_returns_matching_incident_when_keyword_matches_within_window` — keyword "bookings" within 48h window → at least one fabricated INC-*.
- `tests/tools/test_fake_incidents.py::test_returns_empty_list_when_no_incidents_match_keyword` — keyword "nonsense" → empty list, `ok=True`.
- `tests/tools/test_fake_gitlab_grep.py::test_returns_path_and_snippet_when_pattern_matches_seeded_code` — search for "discount_pct" → result with `path` and `snippet`.
- `tests/tools/test_cite_agent.py::test_returns_ok_when_claim_is_present_in_agent_output` — registered agent output "rows=0" + claim "rows=0" → `ok=True`.
- `tests/tools/test_cite_agent.py::test_returns_error_when_claim_is_absent_from_all_agent_outputs` — claim not in any agent output → `ok=False, error="uncited"`.

Risk levels:
- `tests/tools/test_risk.py::test_confirms_all_stub_tools_have_safe_or_elevated_risk` — none of the 6 stubs is `dangerous` (placeholder for when real write-tools land).

## Implementation
- `orchestrator/app/tools/__init__.py` — `Tool` protocol, `ToolRegistry`, `invoke_tool(name, args, registry) -> ToolResult`.
- `orchestrator/app/tools/stubs/`
  - `fake_trino.py` — input: `{sql: str}`; output: `{columns: list[str], rows: list[list[Any]]}`. Hardcoded result table for a small set of recognised patterns; empty for the rest.
  - `fake_schema_lookup.py` — input: `{table: str}`; output: `{columns: [{name, type, nullable}]}`. Reads from `seeds/schemas.json`.
  - `fake_lineage.py` — input: `{table: str, depth: int}`; output: `{upstream: list[str], downstream: list[str]}`. Reads from `seeds/lineage.json`.
  - `fake_incidents.py` — input: `{keywords: list[str], window_hours: int}`; output: `{incidents: [{id, status, summary, started_at}]}`. Seeded.
  - `fake_gitlab_grep.py` — input: `{pattern: str}`; output: `{matches: [{path, line, snippet}]}`. Seeded.
  - `cite_agent.py` — input: `{agent: AgentName, claim: str}`; needs access to current run's agent traces (passed via `ToolContext`). Substring match is sufficient for prototype.
- `orchestrator/app/tools/seeds/` — JSON files for schemas, lineage, incidents, gitlab snippets. Seeded with ~5 plausible tables.
- `orchestrator/app/tools/context.py` — `ToolContext` carrying `trace_ctx` and `run_state` so `cite_agent` can see prior agent outputs.

## Verification
```bash
make test-unit  # 14 tool tests pass
```

## Done when
- [ ] All Test First tests pass.
- [ ] Seeds are JSON, not hardcoded in `.py` files.
- [ ] Every tool has typed `input_schema` and `output_schema`.
