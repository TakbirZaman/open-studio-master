#!/usr/bin/env python3
"""Validate and install open-studio-master into an agent skills folder.

    python install.py                # install to ~/.claude/skills
    python install.py --target agents   # install to ~/.agents/skills
    python install.py --dest <folder>   # install to any folder
    python install.py --check           # validate + run the router tests, copy nothing

Standard library only. Python 3.8+.
"""

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

SKILL = "open-studio-master"
ROOT = Path(__file__).resolve().parent
TARGETS = {
    "claude": Path.home() / ".claude" / "skills",
    "agents": Path.home() / ".agents" / "skills",
}
IGNORE = shutil.ignore_patterns(".git", "__pycache__", "*.pyc", ".gitignore")


def parse_frontmatter(path):
    text = path.read_text(encoding="utf-8")
    if not text.startswith("---"):
        raise ValueError("SKILL.md must start with a '---' frontmatter block")
    end = text.find("\n---", 3)
    if end == -1:
        raise ValueError("SKILL.md frontmatter is not closed with '---'")
    meta = {}
    key = None
    for line in text[3:end].strip("\n").splitlines():
        if not line.strip():
            continue
        if line[:1] not in (" ", "\t") and ":" in line:
            key, _, value = line.partition(":")
            key = key.strip()
            meta[key] = value.strip()
        elif key and line.startswith((" ", "\t")):
            meta[key] = (meta[key] + " " + line.strip()).strip()
    return meta, text[end + 4 :]


def validate(verbose=True, run_tests=True):
    errors, warnings = [], []
    if not (ROOT / "SKILL.md").is_file():
        return ["missing SKILL.md"], warnings
    try:
        meta, body = parse_frontmatter(ROOT / "SKILL.md")
    except ValueError as exc:
        return [str(exc)], warnings

    if meta.get("name") != SKILL:
        errors.append("frontmatter name is %r, expected %r" % (meta.get("name"), SKILL))
    desc = meta.get("description", "")
    if not desc:
        errors.append("description is empty")
    elif len(desc) > 1024:
        errors.append("description is %d chars (limit 1024)" % len(desc))
    if not body.strip():
        errors.append("no body after frontmatter")

    index = ROOT / "references" / "index.json"
    if not index.is_file():
        errors.append("missing references/index.json (run scripts/index_build.py)")
    if not (ROOT / "references" / "aliases.json").is_file():
        errors.append("missing references/aliases.json")

    for script in sorted((ROOT / "scripts").glob("*.py")):
        try:
            compile(script.read_text(encoding="utf-8"), str(script), "exec")
        except SyntaxError as exc:
            errors.append("%s does not compile: %s" % (script.name, exc))

    tests_ok = None
    if run_tests and not errors and (ROOT / "tests" / "test_route.py").is_file():
        out = subprocess.run(
            [sys.executable, str(ROOT / "tests" / "test_route.py")],
            capture_output=True, text=True, cwd=str(ROOT),
        )
        tests_ok = out.returncode == 0
        if not tests_ok:
            for line in (out.stdout or out.stderr).strip().splitlines():
                warnings.append("test: %s" % line)

    if verbose:
        print("validated %s" % SKILL)
        print("  name:        %s" % meta.get("name"))
        print("  description: %d chars" % len(desc))
        print("  scripts:     %d" % len(list((ROOT / "scripts").glob("*.py"))))
        if tests_ok is not None:
            print("  route tests: %s" % ("pass" if tests_ok else "FAIL"))
    return errors, warnings


def install(dest):
    dest = Path(dest).expanduser().resolve()
    if dest == ROOT or ROOT in dest.parents:
        raise SystemExit("error: refusing to install inside the skill's own folder (%s)" % dest)
    dest.mkdir(parents=True, exist_ok=True)
    target = dest / SKILL
    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(ROOT, target, ignore=IGNORE)
    print("installed to %s" % target)
    print("restart your agent, then try: /%s \"upscale this clip\"" % SKILL)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Validate and install the %s skill." % SKILL)
    ap.add_argument("--target", choices=sorted(TARGETS), default="claude")
    ap.add_argument("--dest", type=Path)
    ap.add_argument("--check", action="store_true", help="validate and run tests, copy nothing")
    ap.add_argument("--skip-tests", action="store_true", help="skip the router tests")
    args = ap.parse_args(argv)

    errors, warnings = validate(verbose=not args.check, run_tests=not args.skip_tests)
    for w in warnings:
        print("warning: %s" % w, file=sys.stderr)
    if errors:
        for e in errors:
            print("error: %s" % e, file=sys.stderr)
        print("nothing copied", file=sys.stderr)
        return 1
    if args.check:
        print("ok")
        return 0
    install(args.dest or TARGETS[args.target])
    return 0


if __name__ == "__main__":
    sys.exit(main())