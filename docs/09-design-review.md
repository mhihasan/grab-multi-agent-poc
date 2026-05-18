# 09 — Design Review: Agentic AI Best Practices

**Reviewer perspective:** software architect specializing in agentic systems and engineering-blog-to-PoC translation.
**Scope:** `docs/00-master.md` through `docs/08-runbook.md`.
**Reference frame:** Grab's *"From Firefighting to Building"* blog + current best practices for production-bound agentic systems (Anthropic's "Building effective agents", LangGraph patterns, OpenAI's function-calling/structured-output guidance).

The PoC is well-scoped and the documentation is unusually crisp. Most of the critique below is about *which omissions are healthy for a PoC vs. which will mislead future implementers about how the production system should be shaped*. I've tried to flag the difference explicitly.

---

## TL;DR Verdict

The architecture **gets the macro-shape right** — orchestrator-owned graph, stateless specialist agents, isolated classifier, shared contracts, single writer to durable storage. That's the lesson Grab's blog is teaching and the PoC preserves it cleanly.

But the design has **three categories of issue** that warrant attention before anyone builds on it:

1. **Agentic-pattern issues** — the "agents" are not agents in the LLM-agentic sense (no tool use, no autonomy, no loops). Calling them agents risks teaching the wrong vocabulary.
2. **LLM-determinism gaps** — only the classifier pins JSON mode + temperature 0. The summarizer's no-fabrication rule is enforced by a prompt sentence, not by structure.
3. **Production-rehearsal gaps that PoCs *should* still rehearse** — observability hooks, timeouts/retries that match LLM latency, and prompt versioning. These are cheap to put in and expensive to retrofit.

Score by axis (PoC-appropriate bar, not production):

| Axis | Score | Notes |
|---|---|---|
| Topology fidelity to the blog | 9 / 10 | Faithful, with one wrinkle on agent autonomy |
| Separation of concerns | 9 / 10 | Orchestrator/classifier/agent split is textbook |
| Contract design | 8 / 10 | Pydantic-first is great; missing version & trace fields |
| LLM determinism & safety | 5 / 10 | Inconsistent across services |
| Observability & evaluation | 3 / 10 | Logging only; no traces, no eval harness |
| Failure handling | 4 / 10 | "500 propagates" is fine for PoC, but no timeouts shown |
| Prompt lifecycle | 5 / 10 | Files-in-image works; no versioning or eval path |
| Operability of the demo | 9 / 10 | `make up` story is excellent |

---

## 1. The "Agent" Vocabulary Problem (Conceptual)

**What the docs call an agent:** a FastAPI service that makes exactly one OpenAI call with a fixed system prompt and returns the response.

**What the agentic-systems literature calls an agent:** an LLM in a loop that can decide which tool to call next, observe results, and iterate until done.

By the stricter definition, this PoC has **no agents** — it has *prompted specialists* (sometimes called "prompt chains" or "workflows" in Anthropic's taxonomy). That's fine for the PoC, but worth being explicit because:

- The blog's real agents almost certainly *do* loop (query → observe results → refine query → re-query).
- A future implementer reading these docs may assume the architecture is complete and just swap a stub for a real LLM-with-tools, only to discover the `/run` contract has no shape for multi-step reasoning, tool calls, intermediate observations, or partial results.

**Recommendation:**

- Add a one-paragraph note in `01-architecture.md` § "Why each boundary exists" that explicitly says: *"In the production version, each `/run` endpoint hosts an agent loop (LLM + tools). The PoC collapses that loop into a single LLM call for shape-fidelity, not behavior-fidelity."*
- Consider making `AgentRunResponse` forward-compatible with that future: add an optional `steps: list[AgentStep] = []` (each step has `tool`, `input`, `output`) that today is empty but tomorrow carries the agent's trace. This is a one-line contract change now and a one-quarter migration later.

This isn't a "fix the PoC" comment — it's "name what you've built honestly so the next person doesn't get confused."

---

## 2. LLM Determinism & Safety (Mixed Discipline)

The classifier gets this right: `response_format={"type":"json_object"}`, `temperature=0`, two-shot prompt, strict JSON parse with a clear 500 on failure. That is the right pattern.

The five specialist services do **not** apply equivalent rigor:

| Service | `temperature` | Structured output | Schema validation | Risk |
|---|---|---|---|---|
| classifier | `0` | `json_object` | `ClassifyResponse(**parsed)` | low |
| data_agent | `0.3` | none (free text) | none | medium (free text is fine; but no length cap → token cost) |
| code_search_agent | `0.3` | none | none | medium |
| oncall_agent | `0.3` | none | none | medium |
| enhancement_agent | `0.3` | none | none | **high** — its output is structured (Schema impact / DDL / MR / Test status) but parsed as a string |
| summarizer | `0.3` | none | none | **high** — the "do not invent facts" rule is a prompt sentence, not a constraint |

### Specific concerns

**The enhancement agent's contract lies.** Its prompt promises four labeled sections; downstream code receives `str`. In production, the orchestrator (or a future merge-request bot) will want to extract the DDL, the MR URL, the test status — and will do that with regex. That's a footgun. Even for a PoC, define a `EnhancementOutput` Pydantic model with four fields and have the agent emit JSON. The "shape" lesson the PoC teaches is *more* honest when the structured output is structured.

**The summarizer's "no fabrication" rule is unenforced.** The prompt says *"Do NOT invent facts that none of the agents mentioned"* — but a `temperature=0.3` LLM with a "summarize" instruction will absolutely paraphrase, infer, and occasionally hallucinate causal claims. For a PoC this is acceptable; for the architectural lesson, it's worth noting that **the summarizer is the most dangerous node in the system** (it produces the user-facing answer) and that any production version needs (a) citations back to the prior agent that produced each claim, and (b) a separate verifier pass. Right now the docs treat the summarizer as "structurally identical to the other agents" — it isn't, and the asymmetry should be called out.

**`temperature=0.3` for the specialists is a curious default.** The blog's agents are diagnostic — they want *deterministic* recall of facts the warehouse provides. The variance from 0.3 buys nothing here except plausible-sounding fabrication, which is *exactly* what a demo wants to avoid teaching as best practice. Either drop to 0, or document why 0.3 is intentional (e.g., "stub mode wants variety so two runs feel different"). I'd lean toward dropping to 0.

**Recommendation:**

- Add a `LLM Configuration` table to `01-architecture.md` showing per-service `temperature`, `response_format`, `max_tokens` (currently unset everywhere — also a footgun), and rationale.
- Promote the enhancement agent to structured output.
- Add a "summarizer is special" subsection to `05-service-agents.md` with the two production caveats above.

---

## 3. Observability & Evaluation (Missing the Most Important Thing)

The docs mention observability twice: structured JSON logs to stdout, and an optional `LANGSMITH_API_KEY`. That's not enough scaffolding to teach the architectural lesson, because **observability is half of what makes agentic systems operable**. The blog itself is largely about the trust-and-feedback loop — and you can't have a trust loop without traces.

What's missing that *belongs in a PoC*:

- **Per-request trace ID.** `ChatRequest` should accept an optional `trace_id`; if absent, the orchestrator mints one and propagates it to every downstream service via a header (e.g., `X-Trace-Id`). Costs ~10 lines, makes every log grep-able as a unit. Today the only correlation key is `session_id`, which is fine, but it's not in the agent-to-agent headers — only in the body.
- **A `runs.trace_id` column.** So you can match a Postgres row to a log stream.
- **Token usage capture.** Every OpenAI response includes `usage.{prompt_tokens, completion_tokens}`. Stash those in the per-agent message and aggregate at finalize. This is the single most asked question once a system is in front of stakeholders ("how much did that cost?"). Trivial to add now; awkward to retrofit because it changes the `AgentMessage` shape everyone parses.
- **An eval harness skeleton.** Even a `tests/eval/` folder with 5 hand-labeled questions and an assertion that classifier returns the right `track` ≥ 4/5 of the time would force the discipline that the *most important* prompt in this system (the classifier) has a feedback signal. Without that, the next person to "improve" the classifier prompt has no way to know if they regressed it.

The runbook's "watch the chain in real time" pattern (six `kubectl logs -f` tabs) is fine for a demo but reinforces a habit that doesn't survive contact with a second engineer.

**Recommendation:**

- Add `trace_id` to contracts + propagate via header.
- Add `usage` to `AgentMessage` (Optional fields → backward-compatible).
- Add a `docs/09-evaluation.md` (or similar) sketching what an eval harness would look like even if it's not implemented in MVP.

---

## 4. Failure Handling & Timeouts (PoC-Appropriate But Worth Naming)

The orchestrator uses `httpx.AsyncClient(timeout=30)` for the classifier and `timeout=60` for agents. The blog's real agents may take 30–90 s each; with three agents + summarizer, a slow path easily exceeds 60 s. The 60 s timeout is too tight for the investigation chain *as the docs describe it* (sequential calls, each potentially involving a slow OpenAI response).

Other observations:

- **No retry policy.** OpenAI returns transient 429/500s at meaningful rates; the orchestrator surfaces them as 500 to the user. For a PoC that's documented, fine. For an architecture doc that teaches the *shape*, a one-paragraph "where retries belong" section would help — the canonical answer is "inside the agent service, not in the orchestrator", and the docs don't say that.
- **No circuit-breaker / fallback story.** If `code_search_agent` is down, the investigation chain halts. A future production version probably wants the orchestrator to either skip it or substitute a "this agent was unavailable" placeholder so the summarizer can still produce *something*. Worth a sentence in `01-architecture.md`.
- **The LangGraph checkpointer is implied to enable resume-on-crash, but the docs never show a resume path.** Either remove the implication, or add a `POST /chat/resume?session_id=X` endpoint sketch. As written, it overclaims.
- **`finalize_node` does a fresh asyncpg connection per call.** Fine for PoC. Worth a TODO comment that production wants a pool — and worth naming because someone *will* copy this pattern.

**Recommendation:**

- Bump `httpx` agent timeout to at least 120 s, or document that the investigation chain may exceed it.
- Add a "Failure model" subsection to `01-architecture.md` covering: where retries belong, what a degraded-mode investigation looks like, and what the resume-on-crash story actually is.

---

## 5. Contract & State Design

The `shared/contracts.py` story is great. Things I'd change:

**`SessionState.messages` grows unboundedly and is sent to every subsequent agent.** For a 4-agent chain, the summarizer receives the question + 3 prior messages. That's fine. But each agent receives *all* prior messages, so the data agent on call #1 gets `[]`, code-search on call #2 gets `[data]`, oncall on call #3 gets `[data, code_search]`. Token cost grows quadratically with chain length. Not a PoC problem; worth a one-line "this won't scale past ~6 agents" footnote.

**`prior_messages` is opaque text.** Each agent sees `[{agent: "data_agent", output: "<800 tokens of free text>"}]` and has to figure out what's useful. A more disciplined design would have each agent emit a `summary` (1-2 sentences) alongside the full `output`, and downstream agents see the summaries by default. This is what the summarizer node is, in miniature — and it's the missing primitive that prevents the chain from blowing up. Worth at least a "production version would do this" callout in `05-service-agents.md`.

**`ClassifyResponse.agents` is a free `list[str]`.** Nothing prevents the LLM from returning `["typo_agent"]` and the orchestrator crashing on the first `AGENT_URLS[name]` lookup. Two cheap fixes: (a) `Literal[...]` the agent names, (b) validate post-parse and 500 with a clear message. The docs use the second pattern for the classifier's JSON parse, but not for the agent-name vocabulary. Easy gap to close.

**No prompt version is captured anywhere.** When you swap `services/data_agent/prompts/system.txt` and re-deploy, the Postgres `runs` table loses the ability to tell you *which* prompt produced *which* answer. For a PoC that wants to demo prompt iteration ("swap a prompt, see different output"), this is a glaring miss. Trivial fix: bake a `PROMPT_VERSION` env var (or hash the prompt file at startup) and include it in `AgentMessage`, then in the `runs` row.

---

## 6. Security / Safety Surface

The docs are explicit that PII, SQL validation, and governance checks are out of scope. Good. Two things worth adding even at PoC level:

- **OpenAI key handling in the runbook.** The `sed -i.bak` snippet leaves a `secrets.yaml.bak` containing the key in the working directory and (depending on the user's git habits) potentially in git. The safer `kubectl create secret --dry-run=client -o yaml` form is mentioned second — make it the *only* form shown.
- **No prompt-injection note.** Every agent currently concatenates user text into the prompt with no defense. For a PoC that's fine. But the docs should explicitly note this is a known gap, because a stakeholder watching the demo will ask, and "we'll figure that out later" is a worse answer than "here's where prompt-injection defenses would live: a guard step before classification, and structured-output enforcement at the summarizer."

---

## 7. Things the PoC Gets Right (worth preserving against future "cleanups")

These are the design decisions I would push back on anyone trying to "improve":

- **Sequential investigation chain.** Parallel would be faster and *worse* — it loses the chain-of-reasoning the blog is explicitly built around. The docs say this; preserve it.
- **Star topology, not mesh.** Agents only know the orchestrator. Any future "let agent A call agent B directly" is a serious architectural regression that should require a real RFC, not a refactor.
- **Single Pydantic source of truth in `shared/contracts.py`.** Resist any pressure to "split contracts per service" — drift between services is *the* failure mode of multi-service systems, and the shared module is the cheapest protection.
- **One Postgres writer (orchestrator).** Multi-writer would create race conditions on `runs` and break the single-source-of-truth property. Worth defending.
- **`kind` over a real cluster.** Faster, reproducible, no cloud credentials. Right call.

---

## 8. Prioritized Recommendations

If I had one afternoon to harden this PoC before showing it to engineers internalizing the architecture, I'd do these in order:

1. **(30 min) Add `trace_id` + token-usage capture.** Single biggest observability win; backward-compatible contract change.
2. **(30 min) Constrain the classifier's agent vocabulary.** `Literal[...]` the agent names in `ClassifyResponse`; validate before dispatch.
3. **(45 min) Structured output for the enhancement agent.** Define `EnhancementOutput` Pydantic model, parse it server-side, surface a typed field on `AgentRunResponse`.
4. **(15 min) Drop `temperature` to `0` for diagnostic agents.** Or document why `0.3`.
5. **(20 min) Bake prompt version into `AgentMessage` + `runs` row.** Hash the prompt file at startup; emit the hash with every response.
6. **(60 min) Sketch the eval harness.** Even a 5-question pytest that asserts classifier accuracy is enough to anchor future work.
7. **(30 min) Document the "agent vs. workflow" distinction** in `01-architecture.md` and the "summarizer is the dangerous node" caveat in `05-service-agents.md`.

Items 1–5 are mechanical contract/config changes. Items 6–7 are documentation. Nothing on this list requires changing the topology or the LangGraph shape, which is the part the PoC gets right.

---

## 9. What This PoC Should Be Used For (and Not)

**Good uses:**
- Teaching the orchestrator/classifier/specialist split.
- Demoing that "swap a prompt, see different behavior" is the deployment lifecycle of an agentic system.
- Onboarding a new engineer to LangGraph's state-machine pattern.
- Generating a strawman for "what would a real version need?"

**Bad uses:**
- Inferring that production agents look like a single OpenAI call. (They don't — they loop with tools.)
- Inferring that this is what a robust agentic system looks like end-to-end. (It is missing the observability/eval/safety scaffolding that production demands.)
- Copying the prompt patterns wholesale. (Especially the enhancement agent's "labeled sections in free text" and the summarizer's prompt-only fabrication guard.)

A line in `00-master.md` distinguishing these uses would protect both the PoC's reputation and the architecture's clarity.

---

*End of review. None of the above blocks the PoC from being built and shown; most of it is about whether what gets built also teaches the right lessons for the production system it's a strawman for.*
