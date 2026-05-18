# 09 — Design Review: v2 vs v1 Delta and Remaining Gaps

**Scope:** `docs/00-master.md` through `docs/08-runbook.md` (v2 design).
**Reference frame:** Original design-review findings (v1) cross-checked against v2 decisions.

---

## What v2 Fixed

The v1 design review identified eight issues. v2 addressed all of them:

| v1 Issue | v2 Decision |
|---|---|
| "Agents" are single-call prompts, not agent loops | `AgentLoop` class: LLM-with-tools, iterates until final answer or budget |
| No tool use, no autonomy | 6 typed tool stubs; allowlist per agent; approval gate for dangerous tools |
| Classifier-only JSON mode; rest inconsistent | All LLM calls have explicit temp + response format or structured output |
| No `trace_id` in response | `trace_id` in every `ChatResponse`; all logs/spans carry it |
| No OTel / no eval harness | OTel → Jaeger; pytest eval harness with 4 test categories |
| No timeouts shown | Per-call timeout constants in `reliability/timeouts.py` |
| No retries / circuit breakers | `reliability/retry.py`, `reliability/breaker.py` on every downstream |
| No budget / cost awareness | Per-run + daily budget counters; `cost_usd` in response |

---

## Current Score

| Axis | v1 | v2 | Notes |
|---|---|---|---|
| Topology fidelity to the blog | 9/10 | 9/10 | Agents in-process vs HTTP is a trade-off, not a regression |
| Separation of concerns | 9/10 | 9/10 | Coordinator / AgentLoop / Tool split is clean |
| Real agent behavior | 2/10 | 8/10 | Loops, tools, budgets, approval gates all present |
| Contract design | 8/10 | 9/10 | trace_id, citations, verifier_score, cost_usd now in response |
| LLM determinism & safety | 5/10 | 8/10 | Guardrails chain; input/output PII redaction |
| Observability & evaluation | 3/10 | 9/10 | OTel, structlog, Prometheus, eval harness |
| Failure handling | 4/10 | 9/10 | Retries, circuit breakers, timeouts, graceful degradation |
| Prompt lifecycle | 5/10 | 7/10 | Files in repo, no version pinning or regression eval yet |
| Operability | 9/10 | 9/10 | `make up` story preserved; no k8s needed |

---

## Remaining Gaps (v2)

These are genuine gaps, not deliberate omissions:

### 1. Prompt versioning and regression eval

Prompts live in `.txt` files — easy to change, impossible to roll back in production without a git SHA lookup. A future implementer will want:
- Prompt versioned with a `version` field baked into the filename or config
- A `test_classifier.py`-style fixture that pins golden `(question → track, agents[])` pairs and runs on every PR

**Effort:** Small. The eval harness is already there; add a labeled fixture.

### 2. Memory service indexing is manual

The memory service has a `POST /index` endpoint but nothing in the runbook explains what to index or when. An empty chromadb collection means agents get no RAG context on first run.

**Mitigation for now:** agents work without memory (graceful degradation is wired); they just get no schema/runbook context. Add a `make seed-memory` target that indexes `docs/` and sample schemas.

### 3. `tenant_id` is a reserved field, not enforced

`tenant_id` is in `ChatRequest` and in log/metric labels but is not used as a filter anywhere in `store.py` or in Redis key namespacing.

**Deliberate for prototype.** Document this explicitly so a future implementer knows exactly where to add `WHERE tenant_id = ?` and what Redis key changes are needed.

### 4. Approval gate is CLI-only

`AUTO_APPROVE_TOOLS=false` blocks until a human types `y` in the terminal. This breaks non-interactive environments (CI, Docker compose without a TTY).

**Mitigation:** Set `AUTO_APPROVE_TOOLS=true` in `.env` for compose. The approval gate code path is still exercised in `test_guardrails.py` with a mock.

### 5. No streaming in the eval harness

`POST /chat` supports SSE streaming, but `test_e2e.py` hits the non-streaming endpoint. Streaming is not tested end-to-end.

**Effort:** Medium. `httpx-sse` makes it straightforward; add one streaming test to `test_e2e.py`.

---

## Deliberate Omissions (Not Gaps)

These are out of scope and documented as such:

- **Kubernetes / cloud deployment** — docker-compose only
- **Multi-tenancy enforcement** — field reserved, logic not wired
- **Real tool backends** — all tools are stubs by design
- **Human review UI** — annotation API present, no frontend
- **Auth hardening** — single shared secret, no token rotation, no RBAC
