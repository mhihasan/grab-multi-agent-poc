# v2 — Executable Task Plan

This folder is **planning only**. Real code lives at the project root.

```
grab-multi-agent-poc/
├── docs/                ← v1 documentation (untouched)
├── v2/                  ← planning for the production-grade prototype
│   ├── DESIGN.md
│   ├── TASKS.md         ← this file
│   ├── TASK-CONVENTIONS.md
│   └── TASK-NN-*.md     ← one file per executable task
├── orchestrator/        ← real code (created by TASK-02)
├── services/            ← real code (created by TASK-08/09/10)
├── eval/                ← real tests (created across tasks)
├── docker-compose.yml   ← real infra (created by TASK-15)
├── pyproject.toml       ← real packaging (created by TASK-01)
└── Makefile             ← real automation (created by TASK-15)
```

Every task is **test-first** and uses **`uv`** for all dependency management. Read `TASK-CONVENTIONS.md` before starting — it covers the uv workflow and mandatory `superpowers:test-driven-development` skill usage.

## Sequencing

Tasks are numbered to suggest order but explicit dependencies are listed in each file. Parallelizable lanes are marked.

```
TASK-01  Repo scaffold + tooling baseline                 [no deps]
   │
TASK-02  Contracts + trace primitives                     [01]
   │
   ├──── TASK-03  Tool protocol + stub tools              [02]      ┐
   │                                                                │
   ├──── TASK-04  Reliability primitives                  [02]      │
   │       (retry, breaker, timeout, idempotency)                   │  parallel
   │                                                                │  lane A
   ├──── TASK-05  Observability primitives                [02]      │
   │       (structlog, OTel, Prometheus)                            │
   │                                                                │
   └──── TASK-06  Guardrail primitives                    [02]      ┘
           (input, tool, output, cost)

TASK-07  AgentLoop                                        [03,04,05,06]
   │
TASK-08  Classifier service                               [02,04,05]   ┐
TASK-09  Memory service                                   [02,04,05]   │ parallel
TASK-10  Verifier service                                 [02,04,05]   ┘ lane B
   │
TASK-11  5 specialist agents (configs)                    [07,09]
   │
TASK-12  Run Coordinator                                  [08,10,11]
   │
TASK-13  Orchestrator FastAPI app                         [12,06]
   │
TASK-14  CLI client                                       [13]
   │
TASK-15  docker-compose + Makefile + infra smoke          [13,08,09,10]
   │
TASK-16  E2E + adversarial + resilience eval              [15]
   │
TASK-17  README + runbook                                 [16]
```

## Status

| # | Task | Status |
|---|------|--------|
| 01 | Repo scaffold + tooling baseline                | pending |
| 02 | Contracts + trace primitives                    | pending |
| 03 | Tool protocol + stub tools                      | pending |
| 04 | Reliability primitives                          | pending |
| 05 | Observability primitives                        | pending |
| 06 | Guardrail primitives                            | pending |
| 07 | AgentLoop                                       | pending |
| 08 | Classifier service                              | pending |
| 09 | Memory service                                  | pending |
| 10 | Verifier service                                | pending |
| 11 | 5 specialist agents                             | pending |
| 12 | Run Coordinator                                 | pending |
| 13 | Orchestrator FastAPI app                        | pending |
| 14 | CLI client                                      | pending |
| 15 | docker-compose + Makefile + infra smoke         | pending |
| 16 | E2E + adversarial + resilience eval             | pending |
| 17 | README + runbook                                | pending |

Update this table as tasks complete.
