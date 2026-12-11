"""Lint a SKILL.md: score 0-100 with a one-line fix per failed rule. Exit 1 below --min-score.

Rules and weights are documented in plugin/skills/skill-recorder/references/lint-rules.md. Stdlib only.
"""
import argparse
import json
import os
import re
import sys

from .redact import find_secrets

QUOTED = re.compile(r"\"([^\"\n]{3,80})\"|“([^”\n]{3,80})”|(?<!\w)'([^'\n]{3,80})'(?!\w)")
WHEN = re.compile(r"(?i)\b(use (it |this (skill )?)?(when|whenever|for|if|to)\b|when (the )?user|whenever|"
                  r"triggers? (on|when|for)|invoke (it )?when)")
FILLER = re.compile(r"(?i)\bhelps? (with|you)\b|\bvarious\b|\betc\b|\band (much )?more\b|\bstuff\b|\bthings\b|"
                    r"\bassists? (with|in)\b|\b(many|all kinds of|different) tasks\b")
INPUT = re.compile(r"(?i)^\s*(?:[-*>]\s*)?\**(input|user|prompt|you say|request)\**\s*[:：]")
OUTPUT = re.compile(r"(?i)^\s*(?:[-*>]\s*)?\**(output|result|claude|response|reply|outcome)\**\s*[:：]")
FAILURE_HEAD = re.compile(r"(?i)failure|troubleshoot|when (things|it) go(es)? wrong|\berrors?\b|pitfalls|gotchas")
BOUNDARY_HEAD = re.compile(r"(?i)out of scope|boundar|limitations?|when not to|do not use|don'?t use|non-goals|"
                           r"not for|\bscope\b")


def parse(text):
    """-> (frontmatter dict or None, body lines). Handles quoted values and > / | block scalars."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None, lines
    end = next((i for i in range(1, len(lines)) if lines[i].strip() == "---"), None)
    if end is None:
        return None, lines
    meta, key = {}, None
    for ln in lines[1:end]:
        m = re.match(r"^([A-Za-z0-9_-]+):\s*(.*)$", ln)
        if m and not ln[:1].isspace():
            key, val = m.group(1), m.group(2).strip()
            meta[key] = "" if val in ("|", ">", "|-", ">-", "|+", ">+") else val
        elif key and ln.strip():
            meta[key] = (meta[key] + " " + ln.strip()).strip()
    for k, v in meta.items():
        if len(v) > 1 and v[0] == v[-1] and v[0] in "\"'":
            meta[k] = v[1:-1].replace('\\"', '"') if v[0] == '"' else v[1:-1].replace("''", "'")
    return meta, lines[end + 1:]


def sections(body):
    """-> [(title, non-empty content lines)] for every markdown heading, content up to the next heading of same or higher level."""
    heads = [(i, len(m.group(1)), m.group(2).strip())
             for i, ln in enumerate(body) for m in [re.match(r"^(#{1,6})\s+(.*)$", ln)] if m]
    out = []
    for n, (i, lvl, title) in enumerate(heads):
        stop = next((j for j, l2, _ in heads[n + 1:] if l2 <= lvl), len(body))
        content = [ln for ln in body[i + 1:stop] if ln.strip() and not re.match(r"^#{1,6}\s", ln)]
        out.append((title, content))
    return out


def has_section(secs, pattern):
    return any(pattern.search(t) and c for t, c in secs)


def lint(text):
    meta, body = parse(text)
    desc = (meta or {}).get("description", "")
    name = (meta or {}).get("name", "")
    triggers = {next(g for g in m.groups() if g).strip().lower() for m in QUOTED.finditer(desc)}
    when = WHEN.search(desc)
    what_words = len(QUOTED.sub(" ", desc[: when.start()] if when else desc).split())
    secs = sections(body)
    examples = min(sum(bool(INPUT.match(ln)) for ln in body), sum(bool(OUTPUT.match(ln)) for ln in body))
    secrets = find_secrets(text)
    filler = sorted({m.group(0).lower() for m in FILLER.finditer(desc)})
    n_body = len(body)

    rules = [  # (id, weight, passed, reason, fix)
        ("frontmatter", 5, meta is not None, "no YAML frontmatter",
         "start the file with ---, name:, description:, ---"),
        ("name", 5, bool(re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", name)) and len(name) <= 64,
         "name %r is not kebab-case" % name, "use lowercase words joined by hyphens, e.g. deploy-staging"),
        ("description-length", 10, 50 <= len(desc) <= 400, "description is %d chars" % len(desc),
         "keep the description between 50 and 400 characters"),
        ("triggers", 15, len(triggers) >= 4, "%d quoted trigger phrases, need 4" % len(triggers),
         "add 4+ exact phrases the user types, each in double quotes, to the description"),
        ("what-and-when", 10, bool(when) and what_words >= 4,
         "description lacks a 'Use when ...' clause" if not when else "description does not say what the skill does",
         "write it as '<what it does>. Use when <situation> or the user says \"...\"'"),
        ("examples", 15, examples >= 2, "%d input/output example pairs, need 2" % examples,
         "add 2+ examples as 'Input: ...' then 'Output: ...' lines"),
        ("failure-modes", 15, has_section(secs, FAILURE_HEAD), "no non-empty failure modes section",
         "add '## Failure modes' listing what goes wrong and the fix for each"),
        ("boundaries", 10, has_section(secs, BOUNDARY_HEAD), "no non-empty out-of-scope/boundaries section",
         "add '## Out of scope' saying what the skill does not do and when to stop and ask"),
        ("length", 5, n_body <= 200, "body is %d lines" % n_body, "move long material to references/"),
        ("no-secrets", 5, not secrets, "possible secrets: %s" % ", ".join(secrets),
         "replace keys and tokens with placeholders like YOUR_API_KEY"),
        ("no-filler", 5, not filler, "vague filler in description: %s" % ", ".join(filler),
         "replace vague words with the concrete task and trigger phrases"),
    ]
    score = sum(w for _, w, ok, _, _ in rules if ok)
    failed = [{"rule": r, "weight": w, "reason": why, "fix": fix} for r, w, ok, why, fix in rules if not ok]
    warnings = ["body is %d lines; aim for under 150 and move detail to references/" % n_body] if 150 < n_body <= 200 else []
    return {"score": score, "failed": failed, "warnings": warnings, "secrets": bool(secrets)}


def main(argv=None):
    ap = argparse.ArgumentParser(description="Lint a SKILL.md")
    ap.add_argument("path", help="SKILL.md or the directory that contains it")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--min-score", type=int, default=80)
    args = ap.parse_args(argv)
    path = os.path.join(args.path, "SKILL.md") if os.path.isdir(args.path) else args.path
    try:
        with open(path, encoding="utf-8") as fh:
            res = lint(fh.read())
    except OSError as e:
        print("cannot read %s: %s" % (path, e), file=sys.stderr)
        return 2
    res["passed"] = res["score"] >= args.min_score and not res["secrets"]  # a secret fails regardless of score
    res.update(path=path, min_score=args.min_score)
    if args.json:
        print(json.dumps(res, indent=2))
    else:
        print("%s: %d/100 %s" % (path, res["score"], "PASS" if res["passed"] else "FAIL"))
        for f in res["failed"]:
            print("  FAIL %-18s -%-3d %s -> %s" % (f["rule"], f["weight"], f["reason"], f["fix"]))
        for w in res["warnings"]:
            print("  WARN %s" % w)
    return 0 if res["passed"] else 1

