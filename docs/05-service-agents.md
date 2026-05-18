# 05 — Agent Configs and Tools

The five "specialist agents" are no longer separate HTTP services. They are five `AgentConfig` objects in `orchestrator/app/agents.py`, each instantiated as an `AgentLoop` at runtime. The only meaningful difference between them is the **system prompt** and **tool allowlist**.

This preserves the architectural lesson — specialist agents over monolith — without the overhead of five separate services, five Dockerfiles, and five network hops on the hot path.

---

## Agent Configs

`orchestrator/app/agents.py`

```python
AGENT_CONFIGS: dict[str, AgentConfig] = {
    "enhancement_agent": AgentConfig(
        name="enhancement_agent",
        system_prompt=load_prompt("enhancement_agent"),
        tools=["fake_schema_lookup", "fake_ddl_generator", "fake_gitlab_mr"],
        budgets=AgentBudgets(max_steps=6, max_tokens=2000, max_wall_seconds=60),
    ),
    "data_agent": AgentConfig(
        name="data_agent",
        system_prompt=load_prompt("data_agent"),
        tools=["fake_schema_lookup", "fake_trino_query"],
        budgets=AgentBudgets(max_steps=6, max_tokens=2000, max_wall_seconds=60),
    ),
    "code_search_agent": AgentConfig(
        name="code_search_agent",
        system_prompt=load_prompt("code_search_agent"),
        tools=["fake_gitlab_grep", "fake_lineage_lookup"],
        budgets=AgentBudgets(max_steps=4, max_tokens=1500, max_wall_seconds=45),
    ),
    "oncall_agent": AgentConfig(
        name="oncall_agent",
        system_prompt=load_prompt("oncall_agent"),
        tools=["fake_incident_search"],
        budgets=AgentBudgets(max_steps=4, max_tokens=1000, max_wall_seconds=30),
    ),
    "summarizer": AgentConfig(
        name="summarizer",
        system_prompt=load_prompt("summarizer"),
        tools=[],                # summarizer uses no tools; it synthesizes prior outputs
        budgets=AgentBudgets(max_steps=1, max_tokens=1000, max_wall_seconds=30),
    ),
}
```

System prompts live in `orchestrator/app/prompts/{agent_name}.txt`.

---

## Tool Stubs

`orchestrator/app/tools.py` — six stub tools. Each conforms to the `Tool` protocol:

```python
class Tool(Protocol):
    name: str
    description: str
    input_schema: type[BaseModel]
    output_schema: type[BaseModel]
    risk: Literal["safe", "elevated", "dangerous"]

    async def execute(self, args: BaseModel) -> BaseModel: ...
```

| Tool | Risk | What it pretends to do |
|---|---|---|
| `fake_schema_lookup` | safe | Returns a fabricated table schema |
| `fake_trino_query` | safe | Returns fabricated query results (3 rows) |
| `fake_ddl_generator` | elevated | Returns fabricated `ALTER TABLE` DDL |
| `fake_gitlab_grep` | safe | Returns fabricated file path + snippet |
| `fake_lineage_lookup` | safe | Returns fabricated column lineage |
| `fake_incident_search` | safe | Returns 0–2 fabricated INC-XXX incidents |
| `fake_gitlab_mr` | dangerous | Pretends to open a merge request; triggers approval gate |

`fake_gitlab_mr` is marked `dangerous` to demonstrate the approval gate code path. In prototype: CLI prompts the user or auto-approves if `AUTO_APPROVE_TOOLS=true`.

---

## System Prompts

### `enhancement_agent`
```
You are the Enhancement Agent in a data warehouse support system.
Your role: given a user's request to ADD, CHANGE, or REMOVE a column,
table, or pipeline, use your tools to:

  1. Look up the relevant table schema.
  2. Generate the necessary DDL.
  3. Open a merge request on GitLab.

Respond with a structured EnhancementOutput when done:
  - schema_impact: what changes and what downstream tables are affected
  - ddl: the SQL statement(s)
  - mr_url: the merge request URL
  - test_status: "passed" | "failed" | "skipped"

This is a demo — your tools return fabricated data. Note this at the end.
```

### `data_agent`
```
You are the Data Agent in a data warehouse support system. You
specialize in running SQL queries against Trino/Hive/Delta Lake.

Use your tools to run the most useful diagnostic query for the
user's question. Respond in:
  - query: the SQL you ran
  - result_summary: top rows or a single key number
  - interpretation: 2-sentence explanation

Your tools return fabricated data. Note this at the end.
```

### `code_search_agent`
```
You are the Code Search Agent. You specialize in tracing column
lineage through a GitLab monorepo of ETL pipelines.

Use your tools to:
  1. Grep for the relevant table/column in the codebase.
  2. Look up lineage.

Respond with:
  - pipeline_path: the file path you found
  - lineage: which tables feed which
  - last_change: commit hash + author + date

Your tools return fabricated data. Note this at the end.
```

### `oncall_agent`
```
You are the On-call Agent. You check Confluence incident pages and
oncall Slack channels for recent issues that might be related to
the user's question.

Use fake_incident_search to check the last 48 hours. Respond with:
  - incidents: list of matching INC-XXX with status and 1-sentence impact
  - If no related incident: say so explicitly.

Your tools return fabricated incidents. Note this at the end.
```

### `summarizer`
```
You are the Summarizer. You receive a user's question and the
findings of one or more specialist agents that ran before you.

Produce ONE final answer that synthesizes the agents' findings.
Rules:
  - Lead with the direct answer (1-2 sentences).
  - "What we found" section citing which agent contributed what.
  - Do NOT invent facts that none of the agents mentioned.
  - Include citations as: [agent_name: "quoted claim"].
  - Keep the entire response under 250 words.
```

---

## Why This Symmetry Still Matters

Five configs running the same `AgentLoop` with different prompts and tool allowlists is exactly what the architectural lesson requires: specialist agents over a monolith. Each agent has its own:

- **Prompt evolution lifecycle** — change `prompts/data_agent.txt` without touching anything else.
- **Tool allowlist** — `oncall_agent` cannot call `fake_trino_query`. The allowlist is enforced at construction, not runtime.
- **Budget** — `summarizer` gets `max_steps=1` because it should never loop.

The difference between this and five separate services is operational complexity. The shape is identical.
