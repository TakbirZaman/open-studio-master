#!/usr/bin/env python3
"""Build references/index.json for open-studio-master from an open-higgsfield skills pack.

Run this once, at author time, against the pack:

    python scripts/index_build.py --pack /path/to/open-higgsfield/skills --out references/index.json

It reads every skills/<name>/SKILL.md, the routing table in
video-director/references/routing.md, and the file inventory of each skill, and
writes one compact JSON index. The shipped index means an agent can route a task
without loading 46 SKILL.md files (~37k tokens).

Standard library only. No network, no model calls.
"""

import argparse
import json
import re
import sys
from pathlib import Path

TOKEN_RATIO = 4  # chars per token, a deliberately rough and documented estimate

STAGE_DOC = {
    "plan": "preproduction: bible, shot list, server checks, story",
    "still": "generate keyframe stills",
    "still-fix": "edit an existing still",
    "video": "animate a still, or text to video",
    "video-fix": "transform an existing clip",
    "transition": "bridge two shots",
    "vfx": "add a stylised effect",
    "audio": "voice, music, sfx, mixing",
    "qa": "judge quality, continuity, audit",
    "post": "captions, covers, publish bundles",
    "assembly": "cut the film, upscale, dispatch",
    "control": "control a shot with depth/pose/canny",
    "camera": "explicit camera moves",
}


def read_frontmatter(skill_md):
    """Return (name, description) from a SKILL.md frontmatter block."""
    text = skill_md.read_text(encoding="utf-8", errors="replace")
    if not text.startswith("---"):
        return None, None
    end = text.find("\n---", 3)
    if end == -1:
        return None, None
    block = text[3:end]
    name = None
    desc_parts = []
    collecting = False
    for line in block.splitlines():
        if re.match(r"^name:", line):
            name = line.split(":", 1)[1].strip().strip("\"'")
            collecting = False
        elif re.match(r"^description:", line):
            desc_parts = [line.split(":", 1)[1].strip().strip("\"'")]
            collecting = True
        elif collecting and line[:1] in (" ", "\t"):
            desc_parts.append(line.strip().strip("\"'"))
        elif line.strip() and not line[:1] in (" ", "\t"):
            collecting = False
    return name, " ".join(p for p in desc_parts if p).strip()


def first_sentence(text, limit=200):
    if not text:
        return ""
    cut = re.split(r"(?<=[.!?])\s+", text.strip(), maxsplit=1)[0]
    return cut[:limit]


def inventory(skill_dir):
    """Compact inventory: names grouped by folder, plus token estimates.

    skill_md is counted on its own so a budget can charge exactly what one
    SKILL.md costs, and other_md is the references cost on top of that.
    """
    scripts, workflows, references, assets, other = [], [], [], [], []
    skill_md_tokens = 0
    other_md_tokens = 0
    for path in sorted(skill_dir.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(skill_dir).as_posix()
        if rel.startswith("."):
            continue
        try:
            size = path.stat().st_size
        except OSError:
            continue
        if path.suffix == ".md":
            est = max(1, size // TOKEN_RATIO)
            if rel == "SKILL.md":
                skill_md_tokens = est
            else:
                other_md_tokens += est
        top = rel.split("/", 1)[0]
        if top == "scripts":
            scripts.append(rel)
        elif top == "workflows":
            workflows.append(rel)
        elif top == "references":
            references.append(rel)
        elif top == "assets":
            assets.append(top + "/")
        elif rel != "SKILL.md":
            other.append(rel)
    return {
        "skill_md": skill_md_tokens,
        "other_md": other_md_tokens,
        "scripts": scripts,
        "workflows": workflows,
        "references": references,
        "has_assets": bool(assets),
        "other": other,
    }


def parse_routes(routing_md):
    """Parse the markdown routing table: header, then rows of 9 pipe cells."""
    routes = []
    if not routing_md.is_file():
        return routes
    header = None
    for line in routing_md.read_text(encoding="utf-8", errors="replace").splitlines():
        stripped = line.strip()
        if not stripped.startswith("|"):
            continue
        cells = [c.strip() for c in stripped.strip("|").split("|")]
        if header is None:
            if cells and cells[0] == "id":
                header = cells
            continue
        if len(cells) != len(header) or set("".join(cells)) <= set("-: "):
            continue
        routes.append(dict(zip(header, cells)))
    return routes


def build(pack, out, slim=False):
    skills = []
    skill_md_tokens = 0
    for skill_dir in sorted(p for p in pack.iterdir() if p.is_dir()):
        skill_md = skill_dir / "SKILL.md"
        if not skill_md.is_file():
            continue
        name, desc = read_frontmatter(skill_md)
        inv = inventory(skill_dir)
        skill_md_tokens += inv["skill_md"]
        entry = {
            "name": name or skill_dir.name,
            "dir": skill_dir.name,
            "summary": first_sentence(desc),
            "tokens": inv["skill_md"],
        }
        if slim:
            # The router needs the summary, not the file list. budget.py only needs
            # a reference count. Dropping the inventories takes the index from
            # ~55 KB to ~12 KB, which is most of its size.
            entry["refs"] = len(inv["references"])
        else:
            entry["files"] = inv
            entry["tokens"] = inv["skill_md"]
        if name and name != skill_dir.name:
            entry["name_mismatch"] = True
        skills.append(entry)

    routing_md = pack / "video-director" / "references" / "routing.md"
    routes = parse_routes(routing_md)

    for route in routes:
        route["stage"] = route.get("stage", "")
        route["skill"] = route.get("skill", "")

    stages = {}
    for route in routes:
        stages.setdefault(route["stage"], []).append(route["id"])

    # The need text is the only part an agent searches; keep it, drop the plumbing.
    route_view = [
        {"id": r["id"], "stage": r["stage"], "need": r.get("need", ""), "skill": r["skill"],
         "workflow": r.get("workflow", "-"), "tiers": r.get("tiers", "*"),
         "fallback": r.get("fallback", "-")}
        for r in routes
    ]

    index = {
        "generated_by": "open-studio-master/scripts/index_build.py",
        "source_pack": pack.parent.name,
        "token_estimate": "chars / %d, approximate" % TOKEN_RATIO,
        "counts": {
            "skills": len(skills),
            "routes": len(routes),
            "stages": len(stages),
            "cost_full_pack_skill_md": skill_md_tokens,
        },
        "stages": {k: {"what": STAGE_DOC.get(k, ""), "routes": v} for k, v in sorted(stages.items())},
        "routes": route_view,
        "skills": skills,
    }

    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(index, indent=1, ensure_ascii=True), encoding="utf-8")
    print("wrote %s" % out)
    print("  skills: %d   routes: %d   stages: %d" % (len(skills), len(routes), len(stages)))
    print("  full-pack SKILL.md cost: ~%d tokens; this index: ~%d tokens"
          % (index["counts"]["cost_full_pack_skill_md"], out.stat().st_size // TOKEN_RATIO))
    return index


def main(argv=None):
    ap = argparse.ArgumentParser(description="Build the routing/context index from an open-higgsfield pack.")
    ap.add_argument("--pack", type=Path, required=True, help="path to the pack's skills/ directory")
    ap.add_argument("--out", type=Path, default=Path("references/index.json"))
    ap.add_argument("--slim", action="store_true",
                    help="omit the per-file inventory (recommended for a shipped index)")
    args = ap.parse_args(argv)

    if not args.pack.is_dir():
        print("error: --pack is not a directory: %s" % args.pack, file=sys.stderr)
        return 2
    index = build(args.pack, args.out, slim=args.slim)
    if index["counts"]["skills"] == 0:
        print("error: no SKILL.md found under %s" % args.pack, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())