#!/usr/bin/env python3
"""Estimate the context cost of a studio task BEFORE spending it.

    python scripts/budget.py "make a talking head video with captions"
    python scripts/budget.py --full                 # cost of loading everything
    python scripts/budget.py "upscale this clip" --json

The point: a naive agent loads every SKILL.md it might need (the whole pack is
~37k tokens). This tells you the cheapest sufficient set: the index lookup, the
one or two SKILL.md files the route actually needs, and the scripts to run instead
of reasoning.

It reads references/index.json (token estimates per skill), so it never guesses a
number it cannot source. Estimates are labelled estimates.

Standard library only. No network, no model calls.
"""

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INDEX = ROOT / "references" / "index.json"
ROUTE = ROOT / "scripts" / "route.py"

# Cost of a single tool call / command output an agent must read, roughly.
LOOKUP = 400


def load():
    if not INDEX.is_file():
        raise SystemExit("error: %s missing. Run scripts/index_build.py first." % INDEX)
    return json.loads(INDEX.read_text(encoding="utf-8"))


def route(need, top=1):
    out = subprocess.run(
        [sys.executable, str(ROUTE), need, "--top", str(top), "--json"],
        capture_output=True, text=True, cwd=str(ROOT),
    )
    if out.returncode != 0:
        return []
    return json.loads(out.stdout)


def skill_cost(index, name):
    for s in index["skills"]:
        if s["dir"] == name or s["name"] == name:
            return s
    return None


def plan(index, need, top):
    routes = route(need, top)
    if not routes:
        return None
    chosen = routes[0]
    skill = skill_cost(index, chosen["skill"])
    skill_md = skill.get("tokens", 0) if skill else 0
    has_refs = bool(skill.get("refs") or (skill.get("files") or {}).get("references"))
    return {
        "route": chosen,
        "skill": skill,
        "cost": {
            "router_call": LOOKUP,
            "skill_md": skill_md,
            "one_reference_if_needed": 600 if has_refs else 0,
        },
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description="Estimate context cost of a task before running it.")
    ap.add_argument("need", nargs="?")
    ap.add_argument("--top", type=int, default=1)
    ap.add_argument("--full", action="store_true", help="show the cost of loading the whole pack")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    index = load()
    full = index["counts"]["cost_full_pack_skill_md"]

    if args.full or not args.need:
        if not args.json:
            print("full pack (every SKILL.md loaded): ~%d tokens" % full)
            print("index-only routing (this skill's normal mode): ~%d tokens" % LOOKUP)
            print("saving: ~%d tokens (%.0f%%)" % (full - LOOKUP, 100.0 * (full - LOOKUP) / full))
        else:
            print(json.dumps({"full_pack": full, "index_only": LOOKUP}, indent=1))
        return 0

    result = plan(index, args.need, args.top)
    if not result:
        print("no route matched; nothing to budget", file=sys.stderr)
        return 1

    total = sum(result["cost"].values())
    if args.json:
        print(json.dumps({
            "route": result["route"],
            "skill": result["skill"]["dir"] if result["skill"] else None,
            "cost": result["cost"],
            "estimated_total": total,
            "naive_full_pack": full,
            "saving": full - total,
            "saving_pct": round(100.0 * (full - total) / full, 1),
        }, indent=1))
        return 0

    r = result["route"]
    print("need:   %s" % args.need)
    print("route:  %s  (%s, skill %s)" % (r["id"], r["stage"], r["skill"]))
    print("")
    print("estimated context cost")
    for k, v in result["cost"].items():
        if v:
            print("  %-26s %5d tokens" % (k, v))
    print("  %-26s %5d tokens" % ("TOTAL for this task", total))
    print("")
    print("  full pack if you load every SKILL.md   %5d tokens" % full)
    print("  estimated saving                     %5d tokens (%.0f%%)"
          % (full - total, 100.0 * (full - total) / full))
    print("")
    print("These are estimates from file sizes (chars/4), not a tokenizer count.")
    return 0


if __name__ == "__main__":
    sys.exit(main())