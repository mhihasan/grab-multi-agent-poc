# TASK-17 — README + runbook

**Status:** pending
**Depends on:** TASK-16
**Parallel-safe with:** none
**Estimated effort:** S
**Skill:** none required — documentation task

---

## Goal

A README and runbook that let a new engineer bring up the stack, run the eval suite, and understand the architecture — all from scratch in under 15 minutes.

---

## TDD cycles

### Cycle 1
```
tests/docs/test_readme.py::test_readme_exists_and_is_not_empty
```
```python
from pathlib import Path

README_PATH = Path("README.md")
MINIMUM_BYTES = 500

def test_readme_exists_and_is_not_empty():
    """
    Given the repo root
    When README.md is read
    Then it exists and contains at least 500 bytes — an absent or near-empty
    README means the next engineer will start from zero
    """
    # Assert
    assert README_PATH.exists(), "README.md does not exist"
    assert README_PATH.stat().st_size >= MINIMUM_BYTES, (
        f"README.md is too short ({README_PATH.stat().st_size} bytes)"
    )
```

---

### Cycle 2
```
tests/docs/test_readme.py::test_readme_contains_all_required_sections
```
```python
from pathlib import Path

README_PATH = Path("README.md")
REQUIRED_SECTIONS = [
    "## Prerequisites",
    "## Quick start",
    "## Architecture",
    "## Eval",
    "## Runbook",
]

def test_readme_contains_all_required_sections():
    """
    Given the README.md
    When its headings are checked
    Then all required section headings are present — each section covers a
    distinct audience need: setup, architecture, eval, and ops
    """
    # Arrange
    content = README_PATH.read_text()

    # Assert
    missing = [s for s in REQUIRED_SECTIONS if s not in content]
    assert missing == [], f"Missing README sections: {missing}"
```

---

### Cycle 3
```
tests/docs/test_readme.py::test_make_up_command_appears_in_quick_start_section
```
```python
from pathlib import Path

README_PATH = Path("README.md")
REQUIRED_COMMAND = "make up"

def test_make_up_command_appears_in_quick_start_section():
    """
    Given the README's Quick start section
    When it is scanned for the bring-up command
    Then "make up" appears — a README that doesn't include the bring-up command
    forces the reader to dig through the Makefile
    """
    # Arrange
    content = README_PATH.read_text()
    quick_start_idx = content.find("## Quick start")
    next_section_idx = content.find("\n## ", quick_start_idx + 1)
    section = content[quick_start_idx:next_section_idx]

    # Assert
    assert REQUIRED_COMMAND in section, (
        f"'{REQUIRED_COMMAND}' not found in Quick start section"
    )
```

---

### Cycle 4
```
tests/docs/test_readme.py::test_architecture_section_mentions_all_five_agents
```
```python
from pathlib import Path

README_PATH = Path("README.md")
AGENT_NAMES = [
    "data_agent",
    "code_search_agent",
    "oncall_agent",
    "enhancement_agent",
    "summarizer",
]

def test_architecture_section_mentions_all_five_agents():
    """
    Given the README's Architecture section
    When it is scanned for agent names
    Then all five agent names appear — the architecture section is the mental
    model entry point; missing an agent confuses readers about the system's scope
    """
    # Arrange
    content = README_PATH.read_text()
    arch_idx = content.find("## Architecture")
    next_section_idx = content.find("\n## ", arch_idx + 1)
    section = content[arch_idx:next_section_idx] if next_section_idx > 0 else content[arch_idx:]

    # Assert
    missing = [a for a in AGENT_NAMES if a not in section]
    assert missing == [], f"Agents missing from Architecture section: {missing}"
```

---

### Cycle 5
```
tests/docs/test_readme.py::test_eval_section_includes_make_eval_command
```
```python
from pathlib import Path

README_PATH = Path("README.md")
REQUIRED_COMMAND = "make eval"

def test_eval_section_includes_make_eval_command():
    """
    Given the README's Eval section
    When it is scanned for the eval command
    Then "make eval" appears — contributors must know how to run the eval
    suite before opening a PR
    """
    # Arrange
    content = README_PATH.read_text()
    eval_idx = content.find("## Eval")
    next_section_idx = content.find("\n## ", eval_idx + 1)
    section = content[eval_idx:next_section_idx] if next_section_idx > 0 else content[eval_idx:]

    # Assert
    assert REQUIRED_COMMAND in section, (
        f"'{REQUIRED_COMMAND}' not found in Eval section"
    )
```

---

### Cycle 6
```
tests/docs/test_readme.py::test_runbook_section_includes_make_destroy_command
```
```python
from pathlib import Path

README_PATH = Path("README.md")
REQUIRED_COMMAND = "make destroy"

def test_runbook_section_includes_make_destroy_command():
    """
    Given the README's Runbook section
    When it is scanned for the teardown command
    Then "make destroy" appears — operators must know how to cleanly tear down
    the stack; missing the teardown command leads to orphaned containers
    """
    # Arrange
    content = README_PATH.read_text()
    runbook_idx = content.find("## Runbook")
    next_section_idx = content.find("\n## ", runbook_idx + 1)
    section = content[runbook_idx:next_section_idx] if next_section_idx > 0 else content[runbook_idx:]

    # Assert
    assert REQUIRED_COMMAND in section, (
        f"'{REQUIRED_COMMAND}' not found in Runbook section"
    )
```

---

## Files to create

```
README.md
tests/docs/__init__.py
tests/docs/test_readme.py
```

### Required README structure

```markdown
# grab-multi-agent-poc

## Prerequisites
- uv >= 0.5
- Docker with Compose v2
- (optional) OPENAI_API_KEY for real LLM tests

## Quick start
make up
# then hit the stack:
curl ...

## Architecture
[topology diagram, five agent descriptions, service split rationale]

## Eval
make eval             # unit + adversarial, no key needed
make eval-full        # full suite including e2e, requires OPENAI_API_KEY

## Runbook
### Bring up
make up

### Tear down
make destroy

### Iterate on a single agent
# edit services/orchestrator/app/agents/prompts/data_agent.txt
# then:
make images load
kubectl rollout restart deploy/data-agent
```

---

## Verification
```bash
uv run pytest tests/docs/ -v
```

## Done when
- [ ] All 6 TDD cycles pass.
- [ ] `make up` command in README matches the actual Makefile target.
- [ ] Architecture section renders an ASCII or mermaid diagram.
- [ ] No placeholder text (`TODO`, `FIXME`, `<your-key>`) left in README.
