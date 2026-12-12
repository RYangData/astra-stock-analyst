"""Pure taxonomy tree logic — build, find, validate (no I/O)."""

from __future__ import annotations

import tools.taxonomy as tax
from tools.taxonomy import build_tree, find_node, thin_leaves

LEAVES = [
    {
        "path": ["AI", "Semiconductors", "GPU / AI Accelerators"],
        "description": "Training/inference accelerators",
        "stocks": [{"ticker": "NVDA", "name": "Nvidia"}, {"ticker": "AMD", "name": "AMD"}],
    },
    {
        "path": ["AI", "Semiconductors", "Foundries"],
        "stocks": [{"ticker": "TSM", "name": "TSMC"}, {"ticker": "tsm", "name": "dup"}],
    },
    {
        "path": ["AI", "Data Centers", "Cooling"],
        "stocks": [{"ticker": "VRT", "name": "Vertiv"}],
    },
]


def test_build_tree_structure():
    root = build_tree("AI", LEAVES)
    assert root.name == "AI"
    branches = [c.name for c in root.children]
    assert branches == ["Data Centers", "Semiconductors"]  # sorted
    semis = find_node(root, ["AI", "Semiconductors"])
    assert {c.name for c in semis.children} == {"GPU / AI Accelerators", "Foundries"}


def test_leaf_dedupes_stocks():
    root = build_tree("AI", LEAVES)
    foundries = find_node(root, ["AI", "Semiconductors", "Foundries"])
    assert [s.ticker for s in foundries.stocks] == ["TSM"]  # 'tsm' deduped


def test_all_stocks_rolls_up():
    root = build_tree("AI", LEAVES)
    semis = find_node(root, ["AI", "Semiconductors"])
    tickers = {s.ticker for s in semis.all_stocks}
    assert tickers == {"NVDA", "AMD", "TSM"}  # rolled up from leaves


def test_find_missing_returns_none():
    root = build_tree("AI", LEAVES)
    assert find_node(root, ["AI", "Nope"]) is None
    assert find_node(root, ["WrongRoot"]) is None


def test_thin_leaves_flags_under_minimum():
    root = build_tree("AI", LEAVES)
    thin = thin_leaves(root, minimum=5)
    # all three leaves have <5 stocks
    assert ["AI", "Data Centers", "Cooling"] in thin
    assert len(thin) == 3


def test_leaf_and_counts():
    root = build_tree("AI", LEAVES)
    assert root.leaf_count == 3
    assert find_node(root, ["AI", "Data Centers", "Cooling"]).is_leaf is True
    assert find_node(root, ["AI", "Semiconductors"]).is_leaf is False


def test_path_normalization_adds_root():
    # A leaf whose path omits the root should still attach correctly.
    root = build_tree("AI", [{"path": ["Robotics", "Humanoids"], "stocks": []}])
    assert find_node(root, ["AI", "Robotics", "Humanoids"]) is not None


def test_stray_json_does_not_break_root_discovery(tmp_path, monkeypatch):
    """Regression: a non-tree JSON file in the taxonomy dir must NOT appear as a
    root or crash load_tree (the validation_report.json bug)."""
    monkeypatch.setattr(tax, "TAXONOMY_DIR", tmp_path)
    # a valid tree + a stray report-shaped file
    tax.save_tree(build_tree("AI", LEAVES))
    (tmp_path / "validation_report.json").write_text('{"MBLY": {"ticker": "MBLY"}}')

    assert tax.available_roots() == ["AI"]  # stray file excluded
    assert tax.load_tree("AI") is not None
    assert tax.load_tree("VALIDATION_REPORT") is None  # graceful, no crash
