---
name: open-studio-master
description: Master router for an open-weights AI video studio. Turns one plain-language request - a still, a clip, a talking head, a VFX pass, captions, a full short - into the right skill from a 46-skill ComfyUI pack, without loading the pack. Use whenever the user mentions rendering, keyframes, image or text to video, lip sync, VFX, upscaling, captions, covers, publishing, GPU/Colab, or asks "which skill does this", "make a video", or hands over a short-form video task, even if they never name a technique or a skill.
---

# Open Studio Master

One entry point for a 46-skill open-weights video studio, built so the agent reads
**one SKILL.md instead of forty-six**.

<!-- MIT. Copyright (c) 2026 Takbir Zaman Bhuiyan (@TakbirZaman). -->
<!-- Routes and skill content come from mojomast/open-higgsfield-skills (MIT, Kyle Durepos). See CREDITS.md. -->

## The problem this solves

The pack's own SKILL.md files total **~37,000 tokens**. An agent that guesses which
skills it needs loads several of them and burns most of a context window before it
renders a single frame. This skill replaces that with a lookup:

| Mode | Context cost |
|---|---|
| Load every SKILL.md in the pack | ~37,000 tokens |
| Route with this skill, then read only the one it names | ~1,500 tokens |
| Lookup alone (`route.py`) | ~400 tokens |

Those are estimates from file sizes, not a tokenizer count. `scripts/budget.py`
prints the number for a specific task before you spend it.

## Procedure

**1. Route first. Always.** Never open a pack skill's SKILL.md before routing:

```bash
python scripts/route.py "<the user's request, verbatim>"
```

It prints the best route: `id`, `stage`, `skill`, the workflow file, tiers, fallback,
and which query words matched. If the top route's `need` clearly is not the task,
check the second and third, or browse with `--stage <name>` / `--skill <name>`.

**2. Check the pack is where you think it is.** The scripts resolve
`references/index.json` relative to this skill. If the pack lives elsewhere, point
at it once:

```bash
python scripts/index_build.py --pack <path>/skills --out references/index.json
```

**3. Read exactly one SKILL.md** — the one the route named: `skills/<skill>/SKILL.md`.
Read a reference file only if that SKILL.md says the step needs it.

**4. Run the skill's own script rather than reasoning about its output.** Every
skill that ships a `scripts/*.py` can be checked offline first; doing that is
cheaper and more reliable than asking a model to predict the result.

**5. Say the cost before spending it.** Any step that renders, calls ComfyUI, starts
a Colab session or trains spend real compute. Show the estimate and get a yes -
`budget.py` for context, the pack's own estimate tooling for GPU.

## Rules that are not negotiable

- **Do not bulk-load the pack.** If you find yourself reading more than two
  SKILL.md files for one request, stop and re-route instead.
- **Never claim a render happened.** If ComfyUI was not called, say so.
- **Never invent a route, workflow filename or model name.** The index is generated
  from the pack; if a route is missing, the pack does not have it.
- **Respect the pack's licences.** Several models are non-commercial or
  unverified. `THIRD_PARTY_LICENSES.md` in the pack is the authority, not this file.
- **Human review gates stay.** LoRA training and publishing are gated in the pack;
  do not bypass them because routing was quick.

## What is where

```
SKILL.md                  this file - the procedure
scripts/route.py          need -> route (deterministic, offline, no model calls)
scripts/budget.py         estimated context cost of a task, before you spend it
scripts/index_build.py    regenerate references/index.json from a pack
references/index.json     46 skills, 77 routes, compact
references/aliases.json   curated phrase -> route map, editable
tests/test_route.py       in-suite + held-out routing accuracy
```

## Report format

When a route is chosen, state it in two lines before acting:

```
route:  video.lipsync  (stage video, skill lip-sync)
why:    matched "photo talk", "audio"; fallback video.lipsync_wan
cost:   ~1,500 tokens estimated, no GPU yet
```

Then do the work. One line at the end: what ran, what it cost, what the user must
check.