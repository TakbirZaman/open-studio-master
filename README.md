# open-studio-master

**One entry point for a 46-skill open-weights video studio. Reads one file instead of forty-six.**

```
/open-studio-master "remove the logo from this clip and add captions"
```

> **Status: v1.0.** The router, budget tool and index builder are original and
> tested (35 in-suite + 15 held-out routing cases). The **skills it routes to are
> not mine**: they come from `mojomast/open-higgsfield-skills` (MIT, Kyle Durepos)
> and the 30+ upstream projects credited there. This repo ships **routing and cost
> tooling, not the pack**. You need the pack installed to use a route.

## The problem

The pack's 46 `SKILL.md` files total about **37,000 tokens**. That is most of a
context window, spent before anything renders. So the obvious move - "just load the
skill you need" - only works if you already know which one, and keyword-matching 46
descriptions by eye costs an LLM call every time.

This skill replaces that guess with a deterministic lookup. Total cost for a task:

| Mode | Estimated context |
|---|---|
| Load every SKILL.md | ~37,000 tokens |
| **Route, then read the one SKILL.md it names** | **~1,500 tokens** |
| Lookup only | ~400 tokens |

Estimates are from file sizes (chars/4), not a tokenizer. `scripts/budget.py` prints
the number for your specific task *before* you spend it.

## What it actually does

**1. Route.** `route.py` maps a plain-language request to one of the pack's 77
routes. It is pure standard library, no network, no model call, no API key:

```bash
$ python scripts/route.py "make my photo talk with an audio track"
need: make my photo talk with an audio track

  video.lipsync         score 21.4
    stage    video
    skill    lip-sync
    what     talking head, presenter, dialogue
    workflow ltx23_lipsync_photo.api.json   tiers *   fallback video.lipsync_wan
    matched  alias:make my photo talk, audio, photo, talk
```

**2. Budget.** `budget.py` estimates what that route will cost in context before you
commit:

```bash
$ python scripts/budget.py "make a talking head video with captions"
route:  video.lipsync  (video, skill lip-sync)
  router_call                  400 tokens
  skill_md                     479 tokens
  one_reference_if_needed      600 tokens
  TOTAL for this task         1479 tokens
  full pack if you load every SKILL.md   37122 tokens
  estimated saving          35643 tokens (96%)
```

**3. Index.** `index_build.py` regenerates `references/index.json` from a pack, so
this works against a newer or forked pack rather than a frozen snapshot.

## Honest accuracy

The router is tuned, so its in-suite number is not evidence. The number that matters
is the held-out set, written the way a user types rather than the way the pack's
routing table is worded, and never used for tuning:

```
in-suite accuracy: 35/35 (100%)
held-out accuracy: 14/15 (93%)
```

The remaining miss is a genuine ambiguity: "light this portrait from the left" lands
on `fix.relight_lights` (normal-map relighting) ahead of `fix.relight` (model
relighting). Both are relighting routes, and which is correct depends on the user's
hardware. Run the tests yourself:

```bash
python tests/test_route.py
```

Treat these as **routing accuracy, not rendering accuracy**: the router can send you
to the right skill and the skill can still fail on missing weights.

## Install

Python 3.8+, standard library only. In the folder that holds this README:

```bash
python install.py
```

It validates the skill, runs the router tests, then copies it to
`~/.claude/skills/open-studio-master` - and stops, copying nothing, if a check fails.
Other agents: `python install.py --target agents` or `--dest <folder>`.
`python install.py --check` validates and tests without copying.

Then point it at your pack once:

```bash
python scripts/index_build.py --pack /path/to/open-higgsfield/skills --out references/index.json
```

The shipped index was built from the pack at 46 skills / 77 routes.

## Using it without an agent

Both tools are plain CLIs, useful on their own as a map of the pack:

```bash
python scripts/route.py --list                      # stages and route counts
python scripts/route.py --stage post                # everything in post
python scripts/route.py --skill lip-sync            # every route using a skill
python scripts/route.py "slow motion" --top 5 --json
python scripts/budget.py --full                     # cost of loading the pack
```

## What's in the box

```
SKILL.md                  the procedure the agent follows
scripts/route.py          need -> route; aliases + IDF keyword scoring
scripts/budget.py         estimated context cost per task
scripts/index_build.py    regenerate references/index.json from a pack
references/index.json     46 skills, 77 routes, compact
references/aliases.json   curated phrase -> route map, editable
tests/test_route.py       in-suite + held-out accuracy
install.py                validate, test, install
```

## Limitations, stated plainly

- **It routes, it does not render.** No ComfyUI call, no model, no GPU work lives here.
- **The index is a snapshot.** If the pack adds skills, re-run `index_build.py`.
- **Aliases are hand-curated.** They are a small, auditable file; if your vocabulary
  differs, add phrases to `references/aliases.json` and re-run the tests.
- **English only.** Keyword scoring is tuned to English phrasing.
- **Estimates are chars/4.** Good enough to choose between 1,500 and 37,000 tokens;
  not a tokenizer count.

## Licence and credits

MIT - see [`LICENSE`](LICENSE). Routing tooling, budget tool and index builder are
**original** to this repo, by [@TakbirZaman](https://github.com/TakbirZaman), 2026.

The skills, routes, workflows and model knowledge it navigates are the work of
**Kyle Durepos ([@mojomast](https://github.com/mojomast))** and the 30+ projects
credited per file in that pack's `THIRD_PARTY_LICENSES.md`. **The pack is not
redistributed here.** See [`CREDITS.md`](CREDITS.md) for exactly what is mine and
what is his, and keep the pack's own `LICENSE`, `NOTICE` and `THIRD_PARTY_LICENSES.md`
with it if you redistribute anything.