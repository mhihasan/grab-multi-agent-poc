# TASK-14 — CLI client

**Status:** pending
**Depends on:** TASK-13
**Parallel-safe with:** TASK-15
**Estimated effort:** S
**Skill:** `superpowers:test-driven-development` — invoke before writing any implementation code

---

## Goal

A simple CLI that calls the orchestrator over HTTP and streams SSE events to the terminal. The interactive surface for the demo.

---

## TDD cycles

### Cycle 1
```
tests/cli/test_cli_args.py::test_exits_with_usage_error_when_no_question_is_provided
```
```python
from typer.testing import CliRunner
from cli.__main__ import app

EXIT_CODE_USAGE_ERROR = 2
runner = CliRunner()

def test_exits_with_usage_error_when_no_question_is_provided():
    """
    Given no positional argument on the command line
    When the CLI is invoked
    Then exit code 2 is returned with usage text — callers that omit the
    question receive a clear error rather than a cryptic traceback
    """
    # Act
    result = runner.invoke(app, [])

    # Assert
    assert result.exit_code == EXIT_CODE_USAGE_ERROR
    assert "usage" in result.output.lower() or "missing" in result.output.lower()
```

---

### Cycle 2
```
tests/cli/test_cli_args.py::test_sets_auto_approve_when_flag_is_passed
```
```python
from typer.testing import CliRunner
from cli.__main__ import app
from unittest.mock import patch

runner = CliRunner()

def test_sets_auto_approve_when_flag_is_passed():
    """
    Given --auto-approve is passed
    When the CLI is invoked with a question (request intercepted before network)
    Then the client is configured with auto_approve=True — non-interactive CI
    pipelines must be able to bypass the dangerous-tool approval gate
    """
    # Arrange
    captured_config = {}

    def fake_run(question, config):
        captured_config.update(config)

    with patch("cli.__main__.run_chat", side_effect=fake_run):
        # Act
        runner.invoke(app, ["test question", "--auto-approve"])

    # Assert
    assert captured_config.get("auto_approve") is True
```

---

### Cycle 3
```
tests/cli/test_cli_render.py::test_prints_expected_lines_when_sse_stream_is_rendered
```
```python
from typer.testing import CliRunner
from cli.__main__ import app
from unittest.mock import patch
from tests.cli.fixtures import SAMPLE_SSE_STREAM

runner = CliRunner()

def test_prints_expected_lines_when_sse_stream_is_rendered():
    """
    Given a recorded SSE stream fixture with agent_started, agent_step,
    and complete events
    When the CLI renders the stream
    Then the output contains lines for agent start, step count, and final answer —
    the terminal output is the primary user experience; each key event must
    be visible
    """
    # Arrange
    with patch("cli.__main__.stream_chat", return_value=iter(SAMPLE_SSE_STREAM)):
        # Act
        result = runner.invoke(app, ["test question"])

    # Assert
    output = result.output.lower()
    assert "agent" in output
    assert "answer" in output or "complete" in output
```

---

### Cycle 4
```
tests/cli/test_cli_render.py::test_prints_truncation_warning_when_response_is_truncated
```
```python
from typer.testing import CliRunner
from cli.__main__ import app
from unittest.mock import patch
from tests.cli.fixtures import TRUNCATED_SSE_STREAM

TRUNCATION_INDICATOR = "truncated"
runner = CliRunner()

def test_prints_truncation_warning_when_response_is_truncated():
    """
    Given an SSE stream fixture where the complete event has truncated=true
    When the CLI renders the stream
    Then the output contains a visible truncation warning — users must know
    when they are receiving a partial answer
    """
    # Arrange
    with patch("cli.__main__.stream_chat", return_value=iter(TRUNCATED_SSE_STREAM)):
        # Act
        result = runner.invoke(app, ["test question"])

    # Assert
    assert TRUNCATION_INDICATOR in result.output.lower()
```

---

### Cycle 5
```
tests/cli/test_cli_auth.py::test_includes_bearer_token_from_env_in_request
```
```python
from typer.testing import CliRunner
from cli.__main__ import app
from unittest.mock import patch
import os

CLI_API_KEY = "test-api-key-12345"
runner = CliRunner()

def test_includes_bearer_token_from_env_in_request():
    """
    Given CLI_API_KEY is set in the environment
    When the CLI makes a request to the orchestrator
    Then the Authorization header contains "Bearer <CLI_API_KEY>" —
    the key must come from env so it is not hardcoded or leaked in shell history
    """
    # Arrange
    captured_headers = {}

    def fake_stream(url, question, headers, **kwargs):
        captured_headers.update(headers)
        return iter([])

    with patch.dict(os.environ, {"CLI_API_KEY": CLI_API_KEY}):
        with patch("cli.__main__.stream_chat", side_effect=fake_stream):
            # Act
            runner.invoke(app, ["test question"])

    # Assert
    assert "Authorization" in captured_headers
    assert captured_headers["Authorization"] == f"Bearer {CLI_API_KEY}"
```

---

## Fixture files to create

```python
# tests/cli/fixtures.py
SAMPLE_SSE_STREAM = [
    "event: started\ndata: {}\n\n",
    "event: agent_started\ndata: {\"agent\": \"data_agent\"}\n\n",
    "event: agent_step\ndata: {\"step\": 1}\n\n",
    "event: agent_done\ndata: {\"agent\": \"data_agent\"}\n\n",
    "event: complete\ndata: {\"final_answer\": \"The table has 0 rows.\", \"truncated\": false}\n\n",
]

TRUNCATED_SSE_STREAM = [
    "event: started\ndata: {}\n\n",
    "event: complete\ndata: {\"final_answer\": \"Partial: ...\", \"truncated\": true}\n\n",
]
```

---

## Files to create

```
cli/__init__.py
cli/__main__.py
tests/cli/__init__.py
tests/cli/fixtures.py
tests/cli/test_cli_args.py
tests/cli/test_cli_render.py
tests/cli/test_cli_auth.py
```

New deps in `[project.optional-dependencies].cli` group: `typer>=0.15`, `rich>=14`, `httpx>=0.28`. Installed via `uv sync --extra cli`.

---

## Verification
```bash
uv run pytest tests/cli/ -v
uv run python -m cli "why is bookings empty today?"
```

## Done when
- [ ] All 5 TDD cycles pass.
- [ ] CLI handles SSE disconnect gracefully (clean error, exit 1).
- [ ] Pretty output is gated on TTY; pipe-friendly plain output otherwise.
