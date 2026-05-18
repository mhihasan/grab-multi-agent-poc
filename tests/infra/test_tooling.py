import subprocess

import pytest


@pytest.mark.infra
def test_exits_zero_when_make_test_target_is_invoked():
    result = subprocess.run(["make", "-n", "test"], capture_output=True)
    assert result.returncode == 0


@pytest.mark.infra
def test_exits_zero_when_ruff_checks_clean_repo():
    result = subprocess.run(
        ["uv", "run", "ruff", "check", "--no-fix", "."],
        capture_output=True,
    )
    assert result.returncode == 0


@pytest.mark.infra
def test_exits_zero_when_mypy_checks_orchestrator():
    result = subprocess.run(
        ["uv", "run", "mypy", "orchestrator"],
        capture_output=True,
    )
    assert result.returncode == 0
