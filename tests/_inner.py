"""A pytest run a test starts itself, on as many workers as the run that starts it."""

import sys


def pytest_command(environ, *args: str) -> list[str]:
    """``python -m pytest -q`` with ``args``; ``environ`` is the starting run's, whose worker count it takes."""
    workers = environ.get("PYTEST_XDIST_WORKER_COUNT")
    return ([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"]
            + (["-n", workers, "--dist", "loadscope"] if workers else []) + list(args))
