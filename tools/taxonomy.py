"""Sector taxonomy — build, persist, query the hierarchical sector tree.

The discovery workflow emits a flat list of LEAF nodes (each a full path from the
root + >=5 stocks). `build_tree` folds those into a recursive `SectorNode`.
Trees persist as JSON under data/taxonomy/<root>.json and load back for the
Sector Analysis page. Node lookup by path powers drill-down and the coverage
page's "open in sector explorer" link.

Pure tree logic (build/find/validate) has no I/O and is unit-tested; load/save
touch the filesystem only.
"""

from __future__ import annotations

from pathlib import Path

from models.schemas import SectorNode, TaxonomyStock

ROOT = Path(__file__).resolve().parent.parent
TAXONOMY_DIR = ROOT / "data" / "taxonomy"


def build_tree(root_name: str, leaves: list[dict]) -> SectorNode:
    """Fold a flat list of leaf dicts into a recursive SectorNode.

    Each leaf: {"path": [...], "description": str, "stocks": [{ticker,name},...]}.
    Paths are assumed to start with `root_name`. Intermediate nodes are created
    on demand; stocks attach to the deepest node in each path.
    """
    root = SectorNode(name=root_name, path=[root_name])

    for leaf in leaves:
        path = leaf.get("path") or []
        if not path:
            continue
        # Normalize: ensure the path starts at the root.
        if path[0] != root_name:
            path = [root_name, *path]

        node = root
        for depth in range(1, len(path)):
            seg = path[depth]
            child = next((c for c in node.children if c.name == seg), None)
            if child is None:
                child = SectorNode(name=seg, path=path[: depth + 1])
                node.children.append(child)
            node = child

        if leaf.get("description") and not node.description:
            node.description = leaf["description"]
        seen = {s.ticker.upper() for s in node.stocks}
        for s in leaf.get("stocks", []):
            t = (s.get("ticker") or "").upper().strip()
            if t and t not in seen:
                seen.add(t)
                node.stocks.append(TaxonomyStock(ticker=t, name=s.get("name", t)))

    _sort(root)
    return root


def _sort(node: SectorNode) -> None:
    node.children.sort(key=lambda c: c.name.lower())
    for c in node.children:
        _sort(c)


def find_node(root: SectorNode, path: list[str]) -> SectorNode | None:
    """Locate a node by its full path (including the root segment)."""
    if not path or path[0] != root.name:
        return None
    node = root
    for seg in path[1:]:
        child = next((c for c in node.children if c.name == seg), None)
        if child is None:
            return None
        node = child
    return node


def thin_leaves(root: SectorNode, minimum: int = 5) -> list[list[str]]:
    """Paths of leaf nodes with fewer than `minimum` stocks (validation)."""
    out: list[list[str]] = []

    def walk(n: SectorNode) -> None:
        if n.is_leaf:
            if len(n.stocks) < minimum:
                out.append(n.path)
        else:
            for c in n.children:
                walk(c)

    walk(root)
    return out


def save_tree(root: SectorNode) -> Path:
    """Persist a tree to data/taxonomy/<root>.json (lowercased filename)."""
    TAXONOMY_DIR.mkdir(parents=True, exist_ok=True)
    fp = TAXONOMY_DIR / f"{root.name.lower()}.json"
    fp.write_text(root.model_dump_json(indent=2))
    return fp


def load_tree(root_name: str = "AI") -> SectorNode | None:
    """Load a persisted tree, or None if it doesn't exist / isn't a valid tree."""
    fp = TAXONOMY_DIR / f"{root_name.lower()}.json"
    if not fp.exists():
        return None
    try:
        return SectorNode.model_validate_json(fp.read_text())
    except Exception:  # noqa: BLE001 - stray/invalid JSON in the dir is not a root
        return None


def available_roots() -> list[str]:
    """Root taxonomies that are valid SectorNode trees (ignores stray JSON)."""
    if not TAXONOMY_DIR.exists():
        return []
    roots = []
    for p in TAXONOMY_DIR.glob("*.json"):
        try:
            SectorNode.model_validate_json(p.read_text())
            roots.append(p.stem.upper())
        except Exception:  # noqa: BLE001 - skip non-tree JSON files
            continue
    return sorted(roots)
