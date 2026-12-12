"""Import agent definitions from a local clone of Anthropic's financial-services repo.

Those agents are file-based (system-prompt .md + skills/SKILL.md), written for
Claude Cowork / Managed Agents. This app instead runs each agent's prompt and
skills through its own tool loop. The script writes fsi_agents/<slug>/bundle.json
and fsi_agents/manifest.json (both gitignored: the definitions are the upstream
authors' work and are not redistributed here), and copies the upstream LICENSE
file next to them if the clone has one.

Usually run via scripts/fetch_fsi_agents.sh.
Run: python agent/import_fsi_agents.py <path-to-clone>
"""

from __future__ import annotations

import json
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEST = ROOT / "fsi_agents"


def _frontmatter(md: str) -> tuple[dict, str]:
    """Split YAML-ish frontmatter (name/description/tools) from the body."""
    meta: dict = {}
    body = md
    m = re.match(r"^---\n(.*?)\n---\n(.*)$", md, re.S)
    if m:
        for line in m.group(1).splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                meta[k.strip()] = v.strip()
        body = m.group(2)
    return meta, body.strip()


def main(repo: str) -> None:
    src_root = Path(repo) / "plugins" / "agent-plugins"
    if not src_root.exists():
        print(f"agent-plugins not found at {src_root}")
        sys.exit(1)

    DEST.mkdir(parents=True, exist_ok=True)
    manifest = []

    for agent_dir in sorted(p for p in src_root.iterdir() if p.is_dir()):
        slug = agent_dir.name
        agent_md = next(iter(agent_dir.glob("agents/*.md")), None)
        if not agent_md:
            continue
        meta, body = _frontmatter(agent_md.read_text())

        # Collect skills: name + the SKILL.md content (the body the agent invokes).
        skills = []
        skills_dir = agent_dir / "skills"
        for skill_md in sorted(skills_dir.glob("*/SKILL.md")) if skills_dir.exists() else []:
            s_meta, s_body = _frontmatter(skill_md.read_text())
            skills.append({
                "name": skill_md.parent.name,
                "description": s_meta.get("description", ""),
                "body": s_body,
            })

        # Persist a compact agent bundle.
        out = DEST / slug
        out.mkdir(parents=True, exist_ok=True)
        bundle = {
            "slug": slug,
            "name": meta.get("name", slug),
            "description": meta.get("description", ""),
            "tools": meta.get("tools", ""),
            "system_prompt": body,
            "skills": skills,
        }
        (out / "bundle.json").write_text(json.dumps(bundle, indent=2))

        manifest.append({
            "slug": slug,
            "name": meta.get("name", slug),
            "description": meta.get("description", ""),
            "n_skills": len(skills),
            "skills": [s["name"] for s in skills],
        })
        print(f"  {slug}: {len(skills)} skills, prompt {len(body)} chars")

    (DEST / "manifest.json").write_text(json.dumps(manifest, indent=2))
    for name in ("LICENSE", "LICENSE.md", "LICENSE.txt"):
        lic = Path(repo) / name
        if lic.exists():
            shutil.copy(lic, DEST / "UPSTREAM_LICENSE")
            break
    print(f"\nimported {len(manifest)} agents → {DEST}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit("usage: python agent/import_fsi_agents.py <path-to-financial-services-clone>")
    main(sys.argv[1])
    # tidy up macOS junk if any
    for j in DEST.rglob(".DS_Store"):
        j.unlink(missing_ok=True)
    shutil.rmtree(DEST / "__pycache__", ignore_errors=True)
