"""Test suite for tools/visit-tracker.py.

visit-tracker is a dependency-free stdlib CLI that persists a JSON visit log,
so the Security / Performance / Retry categories are exercised at the level
meaningful for a local counter (no path escape via topic names, bounded
history growth, resilience) rather than against a network.
"""

import json


# --------------------------------------------------------------------------- #
# Unit — get_depth threshold mapping                                          #
# --------------------------------------------------------------------------- #

def test_get_depth_thresholds(vt):
    assert vt.get_depth(1) == "surface"
    assert vt.get_depth(2) == "surface"
    assert vt.get_depth(3) == "shelf"
    assert vt.get_depth(5) == "shelf"
    assert vt.get_depth(6) == "thermocline"
    assert vt.get_depth(10) == "thermocline"
    assert vt.get_depth(11) == "abyss"
    assert vt.get_depth(10_000) == "abyss"


# --------------------------------------------------------------------------- #
# Frame — boundary values                                                     #
# --------------------------------------------------------------------------- #

def test_get_depth_zero_falls_through_to_abyss(vt):
    # 0 matches no defined range; the function's fallthrough returns "abyss".
    # Documents the current boundary behaviour rather than asserting it's ideal.
    assert vt.get_depth(0) == "abyss"


# --------------------------------------------------------------------------- #
# Unit / Integration — log_visit increments and persists                      #
# --------------------------------------------------------------------------- #

def test_log_visit_increments_and_lowercases(vt):
    vt.log_visit("Birefringence")
    vt.log_visit("birefringence")
    data = vt.load_log()
    assert list(data.keys()) == ["birefringence"]  # case-folded to one key
    assert data["birefringence"]["visits"] == 2
    assert data["birefringence"]["first_visited"] is not None
    assert data["birefringence"]["last_visited"] is not None


def test_load_save_roundtrip(vt):
    payload = {"quartz": {"visits": 4, "first_visited": "x",
                          "last_visited": "y", "history": ["y"]}}
    vt.save_log(payload)
    assert vt.load_log() == payload
    # And it is real JSON on disk.
    with open(vt.VISIT_LOG) as f:
        assert json.load(f) == payload


def test_load_log_missing_returns_empty(vt):
    # No file created yet -> empty dict (not an error).
    assert vt.load_log() == {}


# --------------------------------------------------------------------------- #
# Frame / Performance — history is capped at 20 entries no matter the volume   #
# --------------------------------------------------------------------------- #

def test_history_capped_at_20(vt):
    for _ in range(25):
        vt.log_visit("apophyllite")
    data = vt.load_log()
    assert data["apophyllite"]["visits"] == 25       # full count retained
    assert len(data["apophyllite"]["history"]) == 20  # timestamps bounded


def test_many_visits_stay_bounded(vt):
    # Performance/resource: 500 visits keep the history list bounded (O(20)),
    # so the log cannot grow without limit.
    for _ in range(500):
        vt.log_visit("scale")
    data = vt.load_log()
    assert data["scale"]["visits"] == 500
    assert len(data["scale"]["history"]) == 20


# --------------------------------------------------------------------------- #
# Functional — end-to-end: logging drives the reported depth                   #
# --------------------------------------------------------------------------- #

def test_end_to_end_depth_progression(vt):
    for _ in range(6):
        vt.log_visit("fluorite")
    entry = vt.load_log()["fluorite"]
    assert vt.get_depth(entry["visits"]) == "thermocline"


# --------------------------------------------------------------------------- #
# Security — a topic name cannot escape the log file (used as a dict key,      #
# never as a filesystem path).                                                 #
# --------------------------------------------------------------------------- #

def test_topic_with_path_chars_is_treated_as_data(vt, tmp_path):
    vt.log_visit("../../etc/passwd")
    data = vt.load_log()
    assert "../../etc/passwd" in data          # stored verbatim as a key
    # Only the configured log file was written; no stray files escaped.
    written = [p for p in tmp_path.rglob("*") if p.is_file()]
    assert written == [tmp_path / "memory" / "visit-log.json"]


# --------------------------------------------------------------------------- #
# Retry — N/A: no network or transient resource. The meaningful analogue is    #
# that a first-ever call with no existing log still succeeds (load returns {}, #
# save creates the parent dir) — verified by test_log_visit_increments above.  #
# --------------------------------------------------------------------------- #

def test_save_creates_missing_parent_dir(vt):
    # save_log must create the memory/ parent on the very first write.
    vt.save_log({"topic": {"visits": 1, "first_visited": "a",
                           "last_visited": "a", "history": []}})
    assert vt.load_log()["topic"]["visits"] == 1
