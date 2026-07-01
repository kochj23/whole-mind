"""Regression tests for the file-read error handling in branching-search.py.

This file is intentionally self-contained (it loads the tool via importlib
inline, without relying on a shared conftest) so it does not conflict with any
other tests branch that may add its own conftest.

The change under test replaces a bare ``except:`` around the file read with an
explicit ``except (IOError, OSError, UnicodeDecodeError):``. The point is:
expected read failures are still skipped, but *unexpected* errors are no longer
silently swallowed.

Category coverage for this one-line hardening:
- Functional / Frame: the expected read errors are still handled (file skipped).
- Security / robustness: an unexpected error now propagates instead of being
  masked, so real bugs surface.
- Unit / Integration / Performance / Retry: N/A for a single defensive line;
  the tool's behaviour is otherwise covered by the main suite. No transient
  resource exists to retry, so Retry is genuinely not applicable here.
"""

import importlib.util
import sys
from pathlib import Path

import pytest

TOOL = Path(__file__).resolve().parent.parent / "tools" / "branching-search.py"


def _load(tmp_path):
    saved = sys.argv
    sys.argv = ["branching-search.py"]
    try:
        spec = importlib.util.spec_from_file_location("bs_hardening", TOOL)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    finally:
        sys.argv = saved
    mem = tmp_path / "memory"
    mem.mkdir()
    mod.MEMORY_DIR = str(mem)
    mod.MEMORY_MD = str(tmp_path / "MEMORY.md")
    return mod, mem


def test_undecodable_file_still_skipped(tmp_path):
    """Functional: a UnicodeDecodeError-raising file is skipped, not fatal."""
    mod, mem = _load(tmp_path)
    (mem / "good.md").write_text("## S\nspecimen match\n")
    (mem / "bad.md").write_bytes(b"\xff\xfe\x00 specimen match")
    results = mod.search_files(["match"])  # must not raise
    assert len(results) == 1
    assert "bad.md" not in results[0]["file"]


def test_oserror_on_read_is_skipped(tmp_path, monkeypatch):
    """Frame: an OSError while opening a file is caught and the scan continues."""
    mod, mem = _load(tmp_path)
    (mem / "a.md").write_text("## S\nspecimen match\n")

    real_open = open

    def flaky_open(path, *args, **kwargs):
        if str(path).endswith("a.md"):
            raise OSError("simulated permission error")
        return real_open(path, *args, **kwargs)

    monkeypatch.setattr("builtins.open", flaky_open)
    assert mod.search_files(["match"]) == []  # skipped, no exception


def test_unexpected_error_now_propagates(tmp_path, monkeypatch):
    """Security/robustness: the old bare except masked everything; a non-IO
    error must now surface instead of being silently swallowed."""
    mod, mem = _load(tmp_path)
    (mem / "a.md").write_text("## S\nspecimen match\n")

    def boom_open(*args, **kwargs):
        raise ValueError("unexpected programming error")

    monkeypatch.setattr("builtins.open", boom_open)
    with pytest.raises(ValueError):
        mod.search_files(["match"])
