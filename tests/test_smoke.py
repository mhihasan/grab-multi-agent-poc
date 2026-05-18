import sys


def test_passes_if_python_version_is_at_least_3_12():
    assert sys.version_info >= (3, 12)


def test_succeeds_when_orchestrator_package_is_imported():
    import orchestrator  # noqa: F401
