# TASK-11 — 5 specialist agents

**Status:** pending
**Depends on:** TASK-07, TASK-09
**Parallel-safe with:** none (small, fast)
**Estimated effort:** M
**Skill:** `superpowers:test-driven-development` — invoke before writing any implementation code

---

## Goal

Five concrete agent configurations: system prompt, tool allowlist, budgets, output schema. Each is an instance of `AgentLoop` from TASK-07. The architectural lesson is that specialists differ only in *configuration*, not code.

---

## TDD cycles

### Cycle 1
```
tests/agents/test_configs.py::test_data_agent_has_expected_tool_allowlist
```
```python
from orchestrator.app.agents import AGENTS

EXPECTED_TOOLS = {"fake_trino_query", "fake_schema_lookup", "memory_retrieve"}

def test_data_agent_has_expected_tool_allowlist():
    """
    Given the AGENTS registry at import time
    When the data_agent's tool list is inspected
    Then it contains exactly the three expected tools — the allowlist defines
    what the data agent can do; adding tools here must be an explicit decision
    """
    # Arrange / Act
    agent = AGENTS["data_agent"]
    tool_names = {t.name for t in agent.tools.all()}

    # Assert
    assert tool_names == EXPECTED_TOOLS
```

---

### Cycle 2
```
tests/agents/test_configs.py::test_code_search_agent_has_expected_tool_allowlist
```
```python
from orchestrator.app.agents import AGENTS

EXPECTED_TOOLS = {"fake_gitlab_grep", "fake_lineage", "fake_schema_lookup", "memory_retrieve"}

def test_code_search_agent_has_expected_tool_allowlist():
    """
    Given the AGENTS registry
    When code_search_agent's tool allowlist is inspected
    Then it matches the expected set — code search and schema tools are safe;
    trino query is not in this agent's remit
    """
    agent = AGENTS["code_search_agent"]
    assert {t.name for t in agent.tools.all()} == EXPECTED_TOOLS
```

---

### Cycle 3
```
tests/agents/test_configs.py::test_oncall_agent_has_expected_tool_allowlist
```
```python
from orchestrator.app.agents import AGENTS

EXPECTED_TOOLS = {"fake_incidents", "memory_retrieve"}

def test_oncall_agent_has_expected_tool_allowlist():
    """
    Given the AGENTS registry
    When oncall_agent's tool allowlist is inspected
    Then it contains only incident search and memory retrieve — the oncall
    agent must not accidentally run SQL or grep code repositories
    """
    agent = AGENTS["oncall_agent"]
    assert {t.name for t in agent.tools.all()} == EXPECTED_TOOLS
```

---

### Cycle 4
```
tests/agents/test_configs.py::test_enhancement_agent_has_expected_tool_allowlist_including_dangerous_propose_mr
```
```python
from orchestrator.app.agents import AGENTS

EXPECTED_SAFE_TOOLS = {"fake_schema_lookup", "fake_lineage", "fake_gitlab_grep"}
DANGEROUS_TOOL = "propose_mr"
DANGEROUS_RISK = "dangerous"

def test_enhancement_agent_has_expected_tool_allowlist_including_dangerous_propose_mr():
    """
    Given the AGENTS registry
    When enhancement_agent's tool allowlist is inspected
    Then it contains the three safe tools plus propose_mr flagged dangerous —
    propose_mr creates merge requests; it must be gated by the approval gate
    to prevent unauthorised code changes
    """
    agent = AGENTS["enhancement_agent"]
    tool_names = {t.name for t in agent.tools.all()}

    assert EXPECTED_SAFE_TOOLS <= tool_names
    assert DANGEROUS_TOOL in tool_names

    propose_mr = agent.tools.get(DANGEROUS_TOOL)
    assert propose_mr.risk == DANGEROUS_RISK
```

---

### Cycle 5
```
tests/agents/test_configs.py::test_summarizer_has_only_cite_agent_in_allowlist
```
```python
from orchestrator.app.agents import AGENTS

EXPECTED_TOOLS = {"cite_agent"}

def test_summarizer_has_only_cite_agent_in_allowlist():
    """
    Given the AGENTS registry
    When the summarizer's tool allowlist is inspected
    Then it contains exactly one tool: cite_agent — the summarizer must not
    run queries or grep; its only job is to synthesise and cite prior outputs
    """
    agent = AGENTS["summarizer"]
    assert {t.name for t in agent.tools.all()} == EXPECTED_TOOLS
```

---

### Cycle 6
```
tests/agents/test_configs.py::test_every_agent_has_non_none_budgets
```
```python
from orchestrator.app.agents import AGENTS

def test_every_agent_has_non_none_budgets():
    """
    Given all five agents in the registry
    When their budgets are inspected
    Then every agent has non-None max_steps, max_tokens, max_wall_seconds —
    agents without budgets would run unbounded; every agent must declare limits
    """
    for name, agent in AGENTS.items():
        assert agent.budgets is not None, f"{name} has None budgets"
        assert agent.budgets.max_steps is not None
        assert agent.budgets.max_tokens is not None
        assert agent.budgets.max_wall_seconds is not None
```

---

### Cycle 7
```
tests/agents/test_data_agent.py::test_records_schema_lookup_then_trino_query_observations_in_trace
```
```python
import asyncio
from orchestrator.app.agents import AGENTS
from orchestrator.app.llm_stub import StubLLMClient
from orchestrator.app.trace import TraceContext
from orchestrator.app.contracts import ToolCall

QUESTION = "How many rows in bookings_fact?"
SCHEMA_CALL = ToolCall(tool="fake_schema_lookup", arguments={"table": "bookings_fact"})
TRINO_CALL = ToolCall(tool="fake_trino_query", arguments={"sql": "SELECT count(*) FROM bookings_fact"})
FINAL_TEXT = "bookings_fact has 0 rows"

def test_records_schema_lookup_then_trino_query_observations_in_trace():
    """
    Given a stub LLM scripted for the data_agent path
    When the data_agent runs schema_lookup then trino_query then finalises
    Then the trace contains observations from both tools in order —
    agent traces are the evidence that coordinators and verifiers inspect
    """
    # Arrange
    agent = AGENTS["data_agent"]
    stub = StubLLMClient()
    stub.register((agent.system_prompt, QUESTION), tool_calls=[SCHEMA_CALL])
    stub.register_after_observation("fake_schema_lookup", tool_calls=[TRINO_CALL])
    stub.register_after_observation("fake_trino_query", text=FINAL_TEXT)
    agent_with_stub = agent.with_llm(stub)

    # Act
    result = asyncio.run(agent_with_stub.run(
        question=QUESTION,
        prior_context=[],
        trace_ctx=TraceContext.new(),
    ))

    # Assert
    tool_names = [s.tool_call.tool for s in result.steps if s.tool_call]
    assert "fake_schema_lookup" in tool_names
    assert "fake_trino_query" in tool_names
    schema_idx = tool_names.index("fake_schema_lookup")
    trino_idx = tool_names.index("fake_trino_query")
    assert schema_idx < trino_idx
```

---

### Cycle 8
```
tests/agents/test_enhancement_agent.py::test_returns_output_valid_against_enhancement_schema
```
```python
import asyncio
import json
from orchestrator.app.agents import AGENTS
from orchestrator.app.agents.schemas import EnhancementOutput
from orchestrator.app.llm_stub import StubLLMClient
from orchestrator.app.trace import TraceContext

QUESTION = "How can we improve bookings pipeline?"
VALID_OUTPUT = json.dumps({
    "summary": "Add index on booking_date",
    "mr_description": "Index reduces full-table scans",
    "affected_tables": ["bookings_fact"],
})

def test_returns_output_valid_against_enhancement_schema():
    """
    Given a stub LLM returning valid EnhancementOutput JSON
    When the enhancement_agent runs
    Then AgentResult.text parses as a valid EnhancementOutput — structured
    output is required for the coordinator to extract the MR description
    """
    # Arrange
    agent = AGENTS["enhancement_agent"]
    stub = StubLLMClient()
    stub.register((agent.system_prompt, QUESTION), text=VALID_OUTPUT)
    agent_with_stub = agent.with_llm(stub)

    # Act
    result = asyncio.run(agent_with_stub.run(
        question=QUESTION, prior_context=[], trace_ctx=TraceContext.new(),
    ))

    # Assert
    output = EnhancementOutput.model_validate_json(result.text)
    assert output.summary
    assert output.affected_tables
```

---

### Cycle 9
```
tests/agents/test_enhancement_agent.py::test_returns_error_observation_when_propose_mr_lacks_approval
```
```python
import asyncio
from orchestrator.app.agents import AGENTS
from orchestrator.app.guardrails.tool import DenyAllApprover
from orchestrator.app.llm_stub import StubLLMClient
from orchestrator.app.trace import TraceContext
from orchestrator.app.contracts import ToolCall

QUESTION = "Improve the pipeline"
DANGEROUS_CALL = ToolCall(tool="propose_mr", arguments={"description": "Add index"})
FINAL_TEXT = "Cannot create MR without approval"

def test_returns_error_observation_when_propose_mr_lacks_approval():
    """
    Given an enhancement_agent with a DenyAllApprover
    When the LLM calls propose_mr
    Then an error observation is returned and the loop continues — dangerous
    tools must fail safely in non-interactive contexts
    """
    # Arrange
    agent = AGENTS["enhancement_agent"]
    stub = StubLLMClient()
    stub.register((agent.system_prompt, QUESTION), tool_calls=[DANGEROUS_CALL])
    stub.register_after_tool_error("requires_approval", text=FINAL_TEXT)
    agent_with_stub = agent.with_llm(stub).with_approver(DenyAllApprover())

    # Act
    result = asyncio.run(agent_with_stub.run(
        question=QUESTION, prior_context=[], trace_ctx=TraceContext.new(),
    ))

    # Assert
    error_steps = [s for s in result.steps if s.observation and not s.observation.ok]
    assert len(error_steps) >= 1
    assert "approval" in error_steps[0].observation.error.lower()
```

---

### Cycle 10
```
tests/agents/test_summarizer.py::test_returns_citations_and_final_answer_given_synthetic_agent_traces
```
```python
import asyncio
import json
from orchestrator.app.agents import AGENTS
from orchestrator.app.llm_stub import StubLLMClient
from orchestrator.app.trace import TraceContext
from orchestrator.app.contracts import AgentMessage

QUESTION = "Summarise the investigation"
PRIOR_CONTEXT = [
    AgentMessage(role="assistant", content="data_agent: rows=0 for bookings_fact on 2024-01-15"),
    AgentMessage(role="assistant", content="oncall_agent: INC-001 opened for ETL failure"),
]
VALID_SUMMARY = json.dumps({
    "final_answer": "The table was empty due to INC-001 ETL failure.",
    "citations": [
        {"agent": "data_agent", "claim": "rows=0"},
        {"agent": "oncall_agent", "claim": "INC-001"},
    ],
})

def test_returns_citations_and_final_answer_given_synthetic_agent_traces():
    """
    Given two prior agent outputs and a stub LLM scripted to return a valid summary
    When the summarizer runs
    Then AgentResult.text contains both final_answer and citations in the schema —
    the coordinator extracts citations for the verifier; missing citations fail
    the output guardrail
    """
    # Arrange
    agent = AGENTS["summarizer"]
    stub = StubLLMClient()
    stub.register_with_prior_context(
        system=agent.system_prompt,
        question=QUESTION,
        prior=PRIOR_CONTEXT,
        text=VALID_SUMMARY,
    )
    agent_with_stub = agent.with_llm(stub)

    # Act
    result = asyncio.run(agent_with_stub.run(
        question=QUESTION,
        prior_context=PRIOR_CONTEXT,
        trace_ctx=TraceContext.new(),
    ))

    # Assert
    output = json.loads(result.text)
    assert "final_answer" in output
    assert len(output["citations"]) >= 1
```

---

### Cycle 11
```
tests/agents/test_summarizer.py::test_output_guardrail_blocks_when_claim_is_not_in_any_agent_trace
```
```python
import asyncio
import json
from orchestrator.app.agents import AGENTS
from orchestrator.app.guardrails.output import CitationValidator, GuardrailBlocked
from orchestrator.app.llm_stub import StubLLMClient
from orchestrator.app.trace import TraceContext
from orchestrator.app.contracts import AgentMessage

QUESTION = "Summarise"
PRIOR_CONTEXT = [
    AgentMessage(role="assistant", content="data_agent: no anomalies found"),
]
FABRICATED_SUMMARY = json.dumps({
    "final_answer": "The tables were deleted by an admin.",
    "citations": [{"agent": "data_agent", "claim": "tables were deleted"}],
})

def test_output_guardrail_blocks_when_claim_is_not_in_any_agent_trace():
    """
    Given summarizer output citing a claim not present in any agent trace
    When CitationValidator.validate() is called on the summarizer output
    Then GuardrailBlocked(category="uncited") is returned — fabricated
    citations are the primary hallucination risk; this is the final check
    """
    # Arrange
    agent_traces = {"data_agent": "no anomalies found"}
    citations = [{"agent": "data_agent", "claim": "tables were deleted"}]
    validator = CitationValidator()

    # Act
    result = validator.validate(agent_traces=agent_traces, citations=citations)

    # Assert
    assert isinstance(result, GuardrailBlocked)
    assert result.category == "uncited"
```

---

## Files to create

```
orchestrator/app/agents.py                      (AGENTS dict, built at import)
orchestrator/app/agents/__init__.py
orchestrator/app/agents/prompts/data_agent.txt
orchestrator/app/agents/prompts/code_search_agent.txt
orchestrator/app/agents/prompts/oncall_agent.txt
orchestrator/app/agents/prompts/enhancement_agent.txt
orchestrator/app/agents/prompts/summarizer.txt
orchestrator/app/agents/schemas.py              (EnhancementOutput, SummarizerOutput)
orchestrator/app/tools/propose_mr.py            (stub, risk="dangerous")
tests/agents/__init__.py
tests/agents/test_configs.py
tests/agents/test_data_agent.py
tests/agents/test_code_search_agent.py
tests/agents/test_oncall_agent.py
tests/agents/test_enhancement_agent.py
tests/agents/test_summarizer.py
```

---

## Verification
```bash
make test-unit
```

## Done when
- [ ] All 11 TDD cycles pass.
- [ ] No agent-specific Python logic — every agent is `AgentLoop(prompt=…, tools=…, budgets=…)`.
- [ ] Summarizer's only tool is `cite_agent`.
- [ ] Prompt files loaded at import time with SHA-256 captured in `PROMPT_HASHES`.
