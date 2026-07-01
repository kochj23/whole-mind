"""Test suite for tools/branching-search.py.

branching-search is a dependency-free stdlib CLI performing a two-hop scan of
local markdown. Security / Performance / Retry are exercised at the level
meaningful for a local scanner (undecodable input skipped, bounded result
count, resilience to unreadable files) rather than against a network.
"""

import time


def _make_memory(bs, tmp_path, files):
    mem = tmp_path / "memory"
    mem.mkdir(parents=True, exist_ok=True)
    for name, content in files.items():
        (mem / name).write_text(content)
    return mem


# --------------------------------------------------------------------------- #
# Unit — search_files scoring                                                 #
# --------------------------------------------------------------------------- #

def test_search_scores_by_matching_term_count(bs, tmp_path):
    _make_memory(bs, tmp_path, {
        "a.md": "## Optics\nCalcite shows optics clearly\nCalcite alone here\n",
    })
    results = bs.search_files(["calcite", "optics"])
    assert results
    top = results[0]
    assert top["score"] == 2                       # both terms on the line
    assert "Calcite shows optics" in top["text"]
    assert top["section"] == "## Optics"


# --------------------------------------------------------------------------- #
# Unit / Frame — dedup keeps one (highest-scoring) hit per (file, section)     #
# --------------------------------------------------------------------------- #

def test_search_dedupes_by_file_and_section(bs, tmp_path):
    _make_memory(bs, tmp_path, {
        "a.md": "## Optics\nCalcite shows optics clearly\nCalcite alone here\n",
    })
    results = bs.search_files(["calcite", "optics"])
    keys = [(r["file"], r["section"]) for r in results]
    assert len(keys) == len(set(keys))             # no dup (file, section)
    # The kept hit is the higher-scoring one (score 2 beats score 1).
    assert results[0]["score"] == 2


# --------------------------------------------------------------------------- #
# Integration — search across multiple files, ranked                          #
# --------------------------------------------------------------------------- #

def test_search_ranks_across_files(bs, tmp_path):
    _make_memory(bs, tmp_path, {
        "a.md": "## A\nquartz calcite together\n",   # score 2
        "b.md": "## B\nquartz only\n",               # score 1
    })
    results = bs.search_files(["quartz", "calcite"])
    assert [r["score"] for r in results] == sorted(
        [r["score"] for r in results], reverse=True)
    assert results[0]["score"] == 2


def test_search_respects_max_results_per_hop(bs, tmp_path):
    files = {f"f{i}.md": f"## S{i}\nspecimen match line {i}\n"
             for i in range(bs.MAX_RESULTS_PER_HOP + 4)}
    _make_memory(bs, tmp_path, files)
    results = bs.search_files(["match"])
    assert len(results) == bs.MAX_RESULTS_PER_HOP


def test_search_skips_topic_index_file(bs, tmp_path):
    _make_memory(bs, tmp_path, {
        "topic-index.md": "specimen match\n",
        "real.md": "## R\nspecimen match\n",
    })
    results = bs.search_files(["match"])
    assert all("topic-index.md" not in r["file"] for r in results)
    assert len(results) == 1


# --------------------------------------------------------------------------- #
# Unit — extract_branch_keywords filtering                                    #
# --------------------------------------------------------------------------- #

def test_extract_filters_stopwords_originals_and_rare(bs):
    results = [{"context": "signal signal noisegate that that origterm origterm"}]
    kws = bs.extract_branch_keywords(results, original_terms=["origterm"])
    assert kws == ["signal"]      # freq>=2, lowercase, not stop/original
    assert "that" not in kws      # stop word removed
    assert "origterm" not in kws  # original query term removed
    assert "noisegate" not in kws # appears once -> below freq threshold


def test_extract_boosts_proper_nouns(bs):
    results = [{"context": "Malachite Malachite specimen"}]
    kws = bs.extract_branch_keywords(results, original_terms=[])
    assert "Malachite" in kws     # proper-noun boost pushes it over threshold


# --------------------------------------------------------------------------- #
# Functional — full two-hop primitives chain end to end                        #
# --------------------------------------------------------------------------- #

def test_hop1_then_branch_keywords(bs, tmp_path):
    _make_memory(bs, tmp_path, {
        "a.md": "## Optics\nAzurite Azurite pairs with Malachite specimen\n",
    })
    hop1 = bs.search_files(["azurite"])
    assert hop1
    branch = bs.extract_branch_keywords(hop1, ["azurite"])
    assert "Malachite" in branch  # a new keyword surfaced for the second hop


# --------------------------------------------------------------------------- #
# Security — undecodable / hostile input is skipped, not executed             #
# --------------------------------------------------------------------------- #

def test_non_utf8_file_is_skipped(bs, tmp_path):
    mem = _make_memory(bs, tmp_path, {"ok.md": "## S\nspecimen match\n"})
    (mem / "binary.md").write_bytes(b"\xff\xfe\x00 specimen match")
    results = bs.search_files(["match"])          # must not raise
    assert all("binary.md" not in r["file"] for r in results)
    assert len(results) == 1


# --------------------------------------------------------------------------- #
# Performance — bounded time and bounded result count on a larger corpus       #
# --------------------------------------------------------------------------- #

def test_search_large_corpus_is_fast_and_bounded(bs, tmp_path):
    files = {f"f{i}.md": f"## S{i}\n" + "\n".join(
        f"specimen line {j}" for j in range(50)) for i in range(60)}
    _make_memory(bs, tmp_path, files)
    start = time.perf_counter()
    results = bs.search_files(["specimen"])
    elapsed = time.perf_counter() - start
    assert len(results) == bs.MAX_RESULTS_PER_HOP  # output stays bounded
    assert elapsed < 10.0


# --------------------------------------------------------------------------- #
# Retry — N/A: single-pass local scan with no transient resource. The          #
# meaningful analogue (resilience) is that an empty corpus returns [] cleanly  #
# so a caller can proceed instead of erroring.                                 #
# --------------------------------------------------------------------------- #

def test_empty_corpus_returns_empty(bs, tmp_path):
    (tmp_path / "memory").mkdir()
    assert bs.search_files(["anything"]) == []
