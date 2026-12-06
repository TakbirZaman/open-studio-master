#!/usr/bin/env python3
"""Route a plain-language need to the skill that does it, without loading 46 SKILL.md files.

    python scripts/route.py "remove the logo from this clip"
    python scripts/route.py "upscale to 4k" --top 5
    python scripts/route.py --stage post
    python scripts/route.py --skill lip-sync
    python scripts/route.py "talking head" --json

The matcher is a deterministic keyword score against the pack's own routing table
(and every SKILL.md description when --index is built). It reads references/index.json
locally, so the agent spends tokens on one answer instead of on the whole pack.

Standard library only. No network, no model calls.
"""

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_INDEX = ROOT / "references" / "index.json"

STOP = set("""a an the and or of to in on for with without this that these those
my our your it its is are be been into from by as at we you i me please can could
would should make made do does did get got want need using use some any more most
some few several couple just really very
""".split())

# Skills whose vocabulary overlaps a deliverable request but whose role is previs.
# A "make X into Y" request should not be answered by a blocking tool.
WEAK_FOR_DELIVERABLE = {
    "previs-control-passes",
    "shot-planning",
    "story-bible",
    "hook-and-script",
}

# Verbs that mean "do the edit", and verbs that mean "measure the result".
EDIT_VERBS = {"cut", "trim", "remove", "fix", "tighten", "clean", "delete", "strip", "burn", "add"}
AUDIT_VERBS = {"audit", "check", "review", "verify", "score", "judge", "inspect"}
EDIT_STAGES = {"post", "video-fix", "still-fix", "assembly", "transition", "vfx", "still", "video"}
AUDIT_STAGES = {"qa"}

# Verbs that appear across many operations and therefore identify nothing alone.
GENERIC_VERBS = {
    "cut", "remove", "make", "add", "get", "give", "put", "take", "use", "create",
    "generate", "build", "do", "fix", "change", "turn", "run", "send", "show",
}

# Multi-word operation phrases. When one of these appears in both the request and
# a route's need text, it outranks scattered single-word matches.
OPERATION_PHRASES = (
    "dead air", "jump cut", "text to video", "image to video", "3d model",
    "talking head", "voice over", "voiceover", "sound effect", "music bed",
    "slow motion", "frame rate", "camera move", "pose skeleton", "depth map",
    "shot list", "story bible", "remove the background", "transparent background",
    "lip sync", "lipsync", "background music", "burn in", "cover frame",
)

# Words that describe the user's source material rather than the step they want.
PERCEPTUAL_TERMS = (
    "my talking head", "my footage", "my clip", "my video", "my draft",
    "my recording", "in this clip", "in this video", "this clip", "this video",
)
SOURCE_STAGES = {"video", "audio"}
ACTION_STAGES = {"post", "qa"}

TRANSFORM_VERBS = {"turn", "convert", "make", "transform", "animate"}
SOURCE_NOUNS = {"picture", "photo", "image", "still", "frame"}

# Plain English -> the noun this pack actually uses in its routing needs.
SYNONYMS = {
    "beats": "music", "beat": "music", "song": "music", "tune": "music",
    "bigger": "upscale", "larger": "upscale", "res": "upscale", "resolution": "upscale",
    "captions": "captions", "subtitles": "captions", "text": "captions", "srt": "captions",
    "pause": "dead air", "pauses": "dead air", "silence": "dead air", "gap": "dead air",
    "sharp": "soft", "blurry": "soft", "focus": "soft",
    "ship": "publish", "upload": "publish",
    "film": "grade", "cinematic": "grade", "lut": "grade",
    "portrait": "relight", "light": "relight", "lighting": "relight",
    "vertical": "reframe", "horizontal": "reframe", "square": "reframe",
    "joins": "continuity", "jump": "continuity",
    "angles": "angle",
    "watermark": "watermark", "logo": "watermark",
}

# Words that mean "put this on the picture". When paired with a video noun, the
# request is captions, not text removal or text-in-frame generation.
PLACEMENT_VERBS = {"put", "add", "overlay", "burn", "place", "write", "print"}
TEXT_NOUNS = {"text", "caption", "captions", "subtitles", "subtitle", "srt"}
MOTION_NOUNS = {"beats", "beat", "song", "music", "track", "tune", "audio", "sfx"}

# Routes that produce a finished deliverable, rather than an upstream ingredient.
OUTPUT_ROUTES = {
    "audio.voice", "audio.music", "audio.sfx", "audio.mix",
    "post.captions", "post.cover", "post.publish", "post.upscale",
    "post.tighten", "post.interp", "post.reframe", "post.grade",
    "video.t2v", "video.i2v", "video.lipsync", "plan.previs",
}


def tokens(text):
    words = re.findall(r"[a-z0-9][a-z0-9+#.\-]*", text.lower())
    out = []
    for w in words:
        # Split hyphenated compounds so "dead-air" becomes dead + air, matching a
        # user who types "dead air". The phrase layer handles the compound itself.
        for part in re.split(r"[.\-]", w):
            part = part.strip(".-")
            if len(part) >= 2 and part not in STOP:
                out.append(part)
    return out


def load(index_path):
    if not index_path.is_file():
        raise SystemExit(
            "error: %s not found. Run scripts/index_build.py --pack <skills-dir> first." % index_path
        )
    return json.loads(index_path.read_text(encoding="utf-8"))


def load_aliases(path):
    """Curated phrase -> route id map. Missing file is not an error."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data.get("aliases", {})


def match_alias(need, aliases):
    """Return every alias phrase present in the need, with a specificity weight.

    Aliases *nominate* candidates; they never veto the keyword scorer. A single
    winner was wrong: "cut the dead air out of my talking head" matches both
    "dead air" (post.tighten) and "talking head" (video.lipsync), and the edit is
    what the user asked for. Specificity = phrase length plus words, so
    "remove the silence" outranks a bare "remove".
    """
    text = need.lower().replace("-", " ").replace("_", " ")
    found = []
    for phrase, route_id in aliases.items():
        p = phrase.lower().replace("-", " ").replace("_", " ")
        if p in text:
            specificity = len(p) + 4 * len(p.split())
            if route_id in OUTPUT_ROUTES:
                specificity *= 1.25
            found.append((specificity, phrase, route_id))
    found.sort(reverse=True)
    return found


def score_route(query_terms, route, skill_summary, idf, skill_dir="", raw_need=""):
    """IDF-weighted keyword score.

    Two lessons from the test suite are baked in here:

    1. Rare terms carry the signal. Without IDF, "remove a logo from this video
       clip" ranked background-removal above logo-removal because "video" matches
       every route.
    2. Generic verbs carry almost none. "cut" and "remove" match a dozen routes;
       a multi-word operation phrase ("dead air", "3d model") is worth far more.
       Scoring bare verbs at face value let fix.matte outrank the edit the user
       actually asked for.
    """
    hay_id = tokens(route["id"])
    hay_need = tokens(route["need"])
    hay_sum = tokens(skill_summary or "")
    hay_skill = tokens(skill_dir.replace("-", " ").replace("_", " "))
    hay_id_compact = set(hay_id) | set(re.split(r"[.\-_]", route["id"].lower()))

    score = 0.0
    hits = []
    for term in query_terms:
        weight = idf.get(term, 1.0)
        best = 0.0
        if term in hay_id_compact:
            best = 3.0
        elif term in hay_need:
            best = 2.0
        elif term in hay_sum:
            best = 1.2
        elif term in hay_skill:
            best = 1.0
        else:
            if len(term) >= 3:
                for cand in hay_id_compact:
                    if cand.startswith(term) or term.startswith(cand):
                        best = 0.8
                        break
                if not best:
                    for cand in hay_need:
                        if cand.startswith(term) or term.startswith(cand):
                            best = 0.5
                            break
        if best:
            score += best * min(weight, 3.0)
            hits.append(term)

    # Generic-verb damping: a verb alone is not an intent.
    if query_terms and any(t in GENERIC_VERBS for t in query_terms):
        generic_only = all(t in GENERIC_VERBS for t in hits)
        if generic_only:
            score *= 0.45

    # Coverage: the route that explains more of the request ranks higher.
    if query_terms:
        coverage = len(set(hits)) / float(len(set(query_terms)))
        score += 2.0 * coverage

    # Phrase match against curated aliases: an operation phrase ("dead air",
    # "3d model") that the route's own need text names is a strong positive.
    lower_need = route["need"].lower()
    lower_need_norm = lower_need.replace("-", " ").replace("_", " ")
    raw_norm = raw_need.replace("-", " ").replace("_", " ")
    for phrase in OPERATION_PHRASES:
        if phrase in raw_norm and phrase in lower_need_norm:
            score += 6.0
            break

    # Weak-skill penalty for deliverable requests.
    if skill_dir in WEAK_FOR_DELIVERABLE:
        score *= 0.55

    # Naming a source and an action means transformation, not creation. "turn this
    # picture into a moving shot" is image-to-video, but "picture" and "shot" also
    # pull in still and QC routes; without this the transform loses.
    if any(w in TRANSFORM_VERBS for w in query_terms) and any(
        w in SOURCE_NOUNS for w in query_terms
    ):
        if route["id"].startswith("video.i2v") or route["id"].startswith("video.t2v"):
            score += 6.0
        elif route["stage"] == "qa":
            score *= 0.4

    # Plain-English noun swaps the pack's vocabulary does not use.
    for plain, canon in SYNONYMS.items():
        if plain in query_terms and (
            canon in hay_need or canon in hay_id_compact or canon in hay_sum or canon in hay_skill
        ):
            score += 2.5

    # Placement intent: "put text on the video" is captions. Without this it loses
    # to a route whose id happens to contain "text".
    if any(w in PLACEMENT_VERBS for w in query_terms) and any(w in TEXT_NOUNS for w in query_terms):
        if route["id"] == "post.captions" or route["skill"] == "subtitles-captions":
            score += 6.0
        elif "clean_text" in route["id"]:
            score *= 0.4

    # Generation intent for audio: "generate a few beats" is music, not a hook script.
    if any(w in MOTION_NOUNS for w in query_terms):
        if route["id"].startswith("audio."):
            score += 4.0
        elif route["stage"] in ("plan", "assembly", "transition"):
            score *= 0.5

    # Stage-expression match: "cut / remove / tighten" names an edit, not a review.
    if any(w in EDIT_VERBS for w in query_terms):
        if route["stage"] in EDIT_STAGES:
            score *= 1.35
        elif route["stage"] in AUDIT_STAGES:
            score *= 0.75

    # Perception before action: when the request names a perceptual quality of the
    # source ("my talking head", "the dead air"), it describes the material, not the
    # step. A known operating phrase ("dead air") is an action, so it is exempt.
    phrase_hit = any(phrase in raw_norm and phrase in lower_need_norm for phrase in OPERATION_PHRASES)
    if not phrase_hit:
        matched = None
        for quality in PERCEPTUAL_TERMS:
            if quality in raw_need:
                matched = quality
                break
        if matched:
            if route["stage"] in ACTION_STAGES:
                score *= 0.5
            elif route["stage"] in SOURCE_STAGES:
                score *= 1.2
    else:
        # An operating phrase is the strongest short-query signal there is. The
        # route whose own need text names it gets a decisive boost, because
        # "dead air" appears in exactly one route's vocabulary.
        score += 8.0

    if route.get("tiers") and "*" in route["tiers"]:
        score += 0.3
    if route.get("workflow", "-") != "-":
        score += 0.2
    return score, sorted(set(hits))


def build_idf(routes, summaries):
    """Document frequency across routes, turned into an inverse weight."""
    import math
    df = {}
    for r in routes:
        skill = r["skill"].replace("-", " ").replace("_", " ")
        seen = set(tokens(r["id"]) + tokens(r["need"]) + tokens(summaries.get(r["skill"], "")) + tokens(skill))
        for t in seen:
            df[t] = df.get(t, 0) + 1
    n = max(1, len(routes))
    return {t: math.log(1.0 + n / c) for t, c in df.items()}


def run(args):
    index = load(args.index)
    routes = index["routes"]
    summaries = {s["dir"]: s.get("summary", "") for s in index["skills"]}

    if args.skill:
        rows = [r for r in routes if r["skill"] == args.skill]
        if not rows:
            print("no routes for skill %r" % args.skill, file=sys.stderr)
            return 1
        if args.json:
            print(json.dumps(rows, indent=1))
            return 0
        for r in rows:
            print("%-20s %-10s %-14s %s" % (r["id"], r["stage"], r["skill"], r["need"]))
        return 0

    if args.stage:
        rows = [r for r in routes if r["stage"] == args.stage]
        if not rows:
            print("unknown stage %r. known: %s" % (args.stage, ", ".join(sorted(index["stages"]))), file=sys.stderr)
            return 1
        if args.json:
            print(json.dumps(rows, indent=1))
            return 0
        print("stage %s - %s" % (args.stage, index["stages"][args.stage]["what"]))
        for r in rows:
            print("  %-20s %-14s %s" % (r["id"], r["skill"], r["need"]))
        return 0

    if not args.need:
        print("error: give a need, or use --stage / --skill / --list", file=sys.stderr)
        return 2

    query_terms = tokens(args.need)
    idf = build_idf(routes, summaries)

    alias_hits = {}
    if not args.no_alias:
        found = match_alias(args.need, load_aliases(args.aliases))
        by_id = {r["id"] for r in routes}
        for specificity, phrase, route_id in found:
            if route_id in by_id:
                alias_hits.setdefault(route_id, []).append((specificity, phrase))

    scored = []
    for r in routes:
        sc, hits = score_route(query_terms, r, summaries.get(r["skill"], ""), idf, r["skill"], args.need.lower())
        if r["id"] in alias_hits:
            # A curated alias is a strong vote, scaled by how specific its phrase
            # was, but it is a vote and not a veto: the keyword evidence still
            # decides between two nominated candidates.
            best = max(s for s, _ in alias_hits[r["id"]])
            sc += 4.0 + 0.35 * best
            hits = sorted(set(hits) | {"alias:" + alias_hits[r["id"]][0][1]})
        if sc > 0:
            scored.append((sc, hits, r))
    scored.sort(key=lambda x: -x[0])

    if not scored:
        print("no route matched %r. Try --list, or --stage with one of: %s"
              % (args.need, ", ".join(sorted(index["stages"]))), file=sys.stderr)
        return 1

    top = scored[: args.top]
    if args.json:
        print(json.dumps(
            [{"score": round(s, 2), "matched": h, **r} for s, h, r in top], indent=1))
        return 0

    print("need: %s" % args.need)
    for sc, hits, r in top:
        print("\n  %-20s  score %.1f" % (r["id"], sc))
        print("    stage    %s" % r["stage"])
        print("    skill    %s" % r["skill"])
        print("    what     %s" % r["need"])
        print("    workflow %s   tiers %s   fallback %s"
              % (r["workflow"], r["tiers"], r["fallback"]))
        print("    matched  %s" % (", ".join(hits) or "-"))
    print("\nnext: read skills/%s/SKILL.md only if the top route looks wrong."
          % top[0][2]["skill"])
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="Route a need to a pack skill (local, no model calls).")
    ap.add_argument("need", nargs="?", help="plain-language description of the task")
    ap.add_argument("--top", type=int, default=3, help="how many routes to show (default 3)")
    ap.add_argument("--stage", help="list every route in a stage")
    ap.add_argument("--skill", help="list every route that uses a skill folder")
    ap.add_argument("--list", action="store_true", help="list stages and route counts")
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    ap.add_argument("--no-alias", action="store_true", help="ignore references/aliases.json")
    ap.add_argument("--aliases", type=Path, default=ROOT / "references" / "aliases.json")
    ap.add_argument("--index", type=Path, default=DEFAULT_INDEX)
    args = ap.parse_args(argv)

    if args.list:
        index = load(args.index)
        for name, meta in index["stages"].items():
            print("%-12s %2d routes  %s" % (name, len(meta["routes"]), meta["what"]))
        print("\n%d skills, %d routes. Full pack SKILL.md ~%d tokens; this call ~%d."
              % (index["counts"]["skills"], index["counts"]["routes"],
                 index["counts"]["cost_full_pack_skill_md"], 300))
        return 0
    return run(args)


if __name__ == "__main__":
    sys.exit(main())