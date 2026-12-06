#!/usr/bin/env python3
"""Regression tests for the router. Run: python tests/test_route.py

Each case is a plain-language need plus the route id that a working pack would use.
The test passes if the expected route is in the top-N, so one lucky-word tie does
not make the suite flaky, but a genuinely wrong router still fails.
"""

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ROUTE = ROOT / "scripts" / "route.py"

# (need, expected route id, max rank accepted)
CASES = [
    ("make a keyframe still of a character", "still.klein", 1),
    ("generate a hero still with text in frame", "still.klein_base", 2),
    ("remove a logo from this video clip", "vfx.remove", 1),
    ("remove the background from a product photo", "fix.matte", 2),
    ("upscale the final shot to 4k", "post.upscale", 1),
    ("make it slow motion at 60fps", "post.interp", 1),
    ("reframe this 16:9 clip to 9:16 for reel", "post.reframe", 1),
    ("add subtitles to the video", "post.captions", 1),
    ("cut the dead air out of my talking head", "post.tighten", 1),
    ("remove the silence between sentences", "post.tighten", 1),
    ("make a thumbnail and cover frame", "post.cover", 1),
    ("write titles descriptions and hashtags", "post.publish", 1),
    ("sing along lip sync on low vram", "video.lipsync_wan", 2),
    ("make my photo talk with an audio track", "video.lipsync", 1),
    ("animate this still into a video", "video.i2v", 1),
    ("text to video of clouds", "video.t2v", 1),
    ("swap the person in this clip for another actor", "vfx.swap", 2),
    ("add a set on fire effect", "vfx.onetake", 1),
    ("give it a camera dolly move", "camera.fun", 1),
    ("restyle the clip as anime", "vfx.restyle", 1),
    ("generate background music", "audio.music", 1),
    ("generate a sound effect of rain", "audio.sfx", 2),
    ("narrate this script with tts", "audio.voice", 1),
    ("layer narration with ducked music", "audio.mix", 2),
    ("audit the final cut before publishing", "qa.audit", 1),
    ("check quality of the rendered shot", "qa.shot", 1),
    ("write the story bible and cast", "plan.bible", 1),
    ("plan the shots from a script", "plan.shots", 1),
    ("check the server has the models", "plan.preflight", 1),
    ("train a lora for my character", "plan.lora", 1),
    ("remove burned-in subtitles from footage", "post.clean_text", 2),
    ("make an image into a 3d model", "plan.previs", 1),
    ("control the shot with a pose skeleton", "control.pose", 1),
    ("join two shots with a transition", "transition.flf", 2),
    ("spread renders across several gpus", "plan.dispatch", 2),
]

# Held-out paraphrases, worded the way a user types rather than the way the pack's
# routing table is worded. None of these were used to tune the matcher.
HELDOUT = [
    ("turn this picture into a moving shot", "video.i2v", 2),
    ("i need a vertical version for instagram", "post.reframe", 2),
    ("strip the watermark off this footage", "post.clean_watermark", 2),
    ("read my script out loud in a natural voice", "audio.voice", 2),
    ("put text on top of the video", "post.captions", 2),
    ("my video has long pauses, tighten it", "post.tighten", 2),
    ("generate a few beats for the intro", "audio.music", 2),
    ("make the render 2x bigger", "post.upscale", 2),
    ("is this shot sharp enough to ship", "qa.shot", 2),
    ("write the hook and beats for a 30s short", "plan.hook", 2),
    ("check the joins between my shots", "qa.continuity", 2),
    ("light this portrait from the left", "fix.relight", 2),
    ("give me three camera angles of this still", "fix.angle", 3),
    ("pull the product out onto a transparent layer", "fix.matte", 3),
    ("make it look like it was shot on film", "post.grade", 3),
]


def top_ids(need, n=3):
    out = subprocess.run(
        [sys.executable, str(ROUTE), need, "--top", str(n), "--json"],
        capture_output=True, text=True, cwd=str(ROOT),
    )
    if out.returncode != 0:
        return None, out.stderr.strip()
    return json.loads(out.stdout), ""


def main():
    passed = failed = 0
    failures = []
    for need, expected, maxrank in CASES:
        rows, err = top_ids(need, max(maxrank, 3))
        if rows is None:
            failures.append((need, expected, "router error: %s" % err))
            failed += 1
            continue
        ids = [r["id"] for r in rows]
        if expected in ids[:maxrank]:
            passed += 1
        else:
            failures.append((need, expected, "got %s" % ", ".join(ids[:3])))
            failed += 1

    total = passed + failed
    print("in-suite accuracy: %d/%d (%.0f%%)" % (passed, total, 100.0 * passed / total))
    if failures:
        print("\nmisses:")
        for need, expected, got in failures:
            print("  want %-18s  %-46s  %s" % (expected, need[:46], got))

    # Held-out paraphrases, never used to tune the matcher. This is the honest
    # number: it shows whether the routing generalises or was fitted to the suite.
    held_passed = held_failed = 0
    held_misses = []
    for need, expected, maxrank in HELDOUT:
        rows, err = top_ids(need, max(maxrank, 3))
        ids = [r["id"] for r in rows] if rows else []
        if expected in ids[:maxrank]:
            held_passed += 1
        else:
            held_misses.append((need, expected, "got %s" % (", ".join(ids[:3]) or err)))
            held_failed += 1
    held_total = held_passed + held_failed
    print("\nheld-out accuracy: %d/%d (%.0f%%)  <- the number that matters"
          % (held_passed, held_total, 100.0 * held_passed / held_total))
    for need, expected, got in held_misses:
        print("  want %-18s  %-46s  %s" % (expected, need[:46], got))

    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())