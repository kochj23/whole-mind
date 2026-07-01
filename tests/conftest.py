"""Shared fixtures for the whole-mind tools test suite.

Both tools (``tools/visit-tracker.py`` and ``tools/branching-search.py``) have
hyphenated filenames, so they cannot be imported normally — they are loaded
from their file paths with importlib. Each derives module-level globals from
the environment / ``sys.argv`` at import time, so we neutralise ``argv`` while
loading and repoint the relevant globals at a ``tmp_path`` in the fixtures.
"""

import importlib.util
import sys
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parent.parent / "tools"


def _load(name, path):
    saved_argv = sys.argv
    sys.argv = [path.name]
    try:
        spec = importlib.util.spec_from_file_location(name, path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    finally:
        sys.argv = saved_argv


@pytest.fixture
def vt(tmp_path):
    """visit-tracker module with VISIT_LOG pointed at a temp file."""
    module = _load("visit_tracker_tool", TOOLS / "visit-tracker.py")
    module.VISIT_LOG = str(tmp_path / "memory" / "visit-log.json")
    return module


@pytest.fixture
def bs(tmp_path):
    """branching-search module with MEMORY_DIR / MEMORY_MD pointed at temp fixtures."""
    module = _load("branching_search_tool", TOOLS / "branching-search.py")
    module.MEMORY_DIR = str(tmp_path / "memory")
    module.MEMORY_MD = str(tmp_path / "MEMORY.md")  # absent unless a test creates it
    return module
