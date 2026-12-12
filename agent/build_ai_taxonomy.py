"""Build + persist the AI sector taxonomy from the discovery-workflow output.

The workflow agents used inconsistent path conventions (some collapsed the AI
root and the top-level branch into a single "AI / Branch" segment). This script
canonicalizes every path segment-by-segment — stripping any leading "AI / "
prefix and dropping bare "AI" segments — which deterministically merges the
duplicate branches back to the seeded top-level subsectors, then folds the flat
leaves into the recursive tree (union-ing stocks on duplicate paths) and
validates the >=5-stocks-per-leaf rule before saving to data/taxonomy/ai.json.

Usage: python agent/build_ai_taxonomy.py /tmp/ai_taxonomy_raw.json
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tools.taxonomy import build_tree, save_tree, thin_leaves  # noqa: E402


def canon_segment(seg: str) -> str:
    """Strip any leading 'AI / ' prefix from a segment (handles double-nesting).

    Only the literal 'AI / ' prefix is removed, so legitimate names containing
    ' / ' (e.g. 'Retrieval / RAG Frameworks') are preserved intact.
    """
    s = seg.strip()
    while s.startswith("AI / "):
        s = s[len("AI / ") :].strip()
    return s


def canon_path(path: list[str]) -> list[str]:
    """Canonicalize a leaf path to ['AI', <branch>, ...]."""
    out: list[str] = []
    for seg in path:
        s = canon_segment(seg)
        if s and s != "AI":
            out.append(s)
    return ["AI", *out]


def main(raw_path: str) -> None:
    res = json.loads(Path(raw_path).read_text())
    raw_leaves = res["leaves"]

    leaves = []
    for lf in raw_leaves:
        leaves.append(
            {
                "path": canon_path(lf["path"]),
                "description": lf.get("description", ""),
                "stocks": lf.get("stocks", []),
            }
        )

    tree = build_tree("AI", leaves)

    # Validate the >=5-stocks rule the user required.
    thin = thin_leaves(tree, minimum=5)
    branches = [c.name for c in tree.children]

    print(f"branches (level 1): {len(branches)}")
    print(f"total leaves: {tree.leaf_count}")
    print(f"total unique stocks: {len(tree.all_stocks)}")
    print(f"thin leaves (<5 stocks): {len(thin)}")
    if thin:
        for p in thin[:20]:
            print("  THIN:", " / ".join(p))

    fp = save_tree(tree)
    print(f"saved -> {fp}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "/tmp/ai_taxonomy_raw.json")
