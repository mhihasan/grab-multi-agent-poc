# Executable TDD Task Plan

This folder contains test-first implementation tasks. Every task is independently executable, test-driven, and verifiable without the next task.

```
grab-multi-agent-poc/
├── docs/plans/          ← design + architecture docs (authoritative spec)
├── docs/tasks/          ← executable TDD task files (this folder)
├── orchestrator/        ← real code (created by tasks below)
├── services/            ← real code (classifier, memory, verifier)
├── cli/                 ← real code (CLI client)
├── eval/                ← real tests (eval harness)
├── docker-compose.yml   ← infra
├── pyproject.toml       ← packaging
└── Makefile             ← automation
```

Read `TASK-CONVENTIONS.md` before starting. It covers the pytest-expert rules, TDD cadence, uv workflow, and how to use the `superpowers:test-driven-development` skill.

---

## Dependency graph

```
TASK-01  Repo scaffold + tooling baseline                 [no deps]
   │
TASK-02  Contracts + trace primitives                     [01]
   │
   ├──── TASK-03  Tool protocol + stub tools              [02]      ┐
   │                                                                │
   ├──── TASK-04  Reliability primitives                  [02]      │
   │                                                                │  parallel
   ├──── TASK-05  Observability primitives                [02]      │  lane A
   │                                                                │
   └──── TASK-06  Guardrail primitives                    [02]      ┘

TASK-07  AgentLoop                                        [03,04,05,06]
   │
TASK-08  Classifier service                               [02,04,05]   ┐
TASK-09  Memory service                                   [02,04,05]   │ parallel
TASK-10  Verifier service                                 [02,04,05]   ┘ lane B
   │
TASK-11  5 specialist agents                              [07,09]
   │
TASK-12  Run Coordinator                                  [08,10,11]
   │
TASK-13  Orchestrator FastAPI app                         [12,06]
   │
TASK-14  CLI client                                       [13]         ┐ parallel
TASK-15  docker-compose + Makefile + infra smoke          [13,08,09,10]┘ lane C
   │
TASK-16  E2E + adversarial + resilience eval              [15]
   │
TASK-17  README + runbook                                 [16]
```

---

## Status

| # | Task | Cycles | Status |
|---|------|--------|--------|
| 01 | Repo scaffold + tooling baseline | 5 | pending |
| 02 | Contracts + trace primitives | 18 | pending |
| 03 | Tool protocol + stub tools | 17 | pending |
| 04 | Reliability primitives | 17 | pending |
| 05 | Observability primitives | 13 | pending |
| 06 | Guardrail primitives | 24 | pending |
| 07 | AgentLoop | 15 | pending |
| 08 | Classifier service | 10 | pending |
| 09 | Memory service | 12 | pending |
| 10 | Verifier service | 9 | pending |
| 11 | 5 specialist agents | 11 | pending |
| 12 | Run Coordinator | 12 | pending |
| 13 | Orchestrator FastAPI app | 13 | pending |
| 14 | CLI client | 5 | pending |
| 15 | docker-compose + Makefile + infra smoke | 11 | pending |
| 16 | E2E + adversarial + resilience eval | 10 | pending |
| 17 | README + runbook | 6 | pending |

**Total TDD cycles: 208**

Update status to `in_progress` when you start a task and `done` when all cycles pass.
