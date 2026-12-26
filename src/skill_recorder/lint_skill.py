"""Lint a SKILL.md: score 0-100 with a one-line fix per failed rule. Exit 1 below --min-score.

Rules and weights are documented in plugin/skills/skill-recorder/references/lint-rules.md. Stdlib only.
"""
import argparse
import collections
import glob
import json
import os
import re
import sys
from urllib.parse import unquote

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

# Template text nobody filled in: `<describe the step>`. Not HTML, not `<target>`-style parameters.
UNFILLED = re.compile(r"<(?:\.{3}|…|[A-Za-z](?=[^<>\n]*\s)[^<>\n=]*[^<>\n=/])>")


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


def yaml_problem(lines):
    """Why the name/description lines are not the plain YAML they look like, or None."""
    end = next((i for i in range(1, len(lines)) if lines[i].strip() == "---"), 0)
    key, block = None, False
    for ln in lines[1:end]:
        m = re.match(r"^([A-Za-z0-9_-]+):\s*(.*)$", ln)
        if m:
            key, val = m.group(1), m.group(2).strip()
            block = val[:1] in ("|", ">", '"', "'")  # block scalar or quoted: free text allowed
        else:
            val = ln.strip()
        if key not in ("name", "description") or block:
            continue
        if re.search(r":(\s|$)", val):
            return "%s has an unquoted ': ', which is invalid YAML" % key
        if re.search(r"\s#", val):
            return "%s has an unquoted ' #', which YAML cuts off as a comment" % key
        if m and val[:1] in tuple("[{&*!%@`"):
            return "%s starts with %r, which needs quotes in YAML" % (key, val[0])
    return None


def fenced(body):
    """Indexes of the lines inside ``` or ~~~ code blocks."""
    out, mark = set(), None
    for i, ln in enumerate(body):
        m = re.match(r"^\s*(`{3,}|~{3,})(.*)$", ln)
        if mark:
            out.add(i)
            if m and m.group(1).startswith(mark) and not m.group(2).strip():
                mark = None
        elif m:
            out.add(i)
            mark = m.group(1)
    return out


def sections(body):
    """-> [(title, non-empty content lines)] for every markdown heading, content up to the next heading of same or higher level.

    The document title (an H1 that comes first) and `# comments` in code blocks are not sections."""
    code = fenced(body)
    heads = [(i, len(m.group(1)), m.group(2).strip())
             for i, ln in enumerate(body) if i not in code for m in [re.match(r"^(#{1,6})\s+(.*)$", ln)] if m]
    out = []
    for n, (i, lvl, title) in enumerate(heads):
        if n == 0 and lvl == 1:
            continue
        stop = next((j for j, l2, _ in heads[n + 1:] if l2 <= lvl), len(body))
        content = [body[k] for k in range(i + 1, stop)
                   if body[k].strip() and (k in code or not re.match(r"^#{1,6}\s", body[k]))]
        out.append((title, content))
    return out


def trigger_phrases(desc):
    """Quoted phrases in a description; case and punctuation do not make a phrase different."""
    phrases = (re.sub(r"[\W_]+", " ", next(g for g in m.groups() if g)).strip().lower() for m in QUOTED.finditer(desc))
    return {p for p in phrases if p}


LINK = re.compile(r"\[[^\]\n]*\]\(<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\)")
SKILL_FILE = re.compile(r"`(?:<skill-dir>/|\./)?((?:references|scripts|assets)/[\w./-]+\.\w+)`")


def missing_files(text, folder):
    """Files the skill links to, or names as `references/x.md`, that are not in its folder."""
    _, body = parse(text)
    code = fenced(body)
    prose = "\n".join(ln for i, ln in enumerate(body) if i not in code)
    names = SKILL_FILE.findall(prose)
    for target in LINK.findall(re.sub(r"`[^`\n]*`", "", prose)):
        target = target.split("#")[0].split("?")[0]
        if target and not re.match(r"[a-z][a-z0-9+.-]*:|/|~", target, re.I) and not re.search(r"[<>{}$*]|\.\.\.", target):
            names.append(unquote(target))
    return sorted({n for n in names if not os.path.exists(os.path.join(folder, n))})


def find_skills(path):
    """SKILL.md files for a path: the file, a skill's folder, or a folder of skills."""
    if not os.path.isdir(path) or os.path.isfile(os.path.join(path, "SKILL.md")):
        return [os.path.join(path, "SKILL.md") if os.path.isdir(path) else path]
    return sorted(glob.glob(os.path.join(glob.escape(path), "*", "SKILL.md")))


def has_section(secs, pattern):
    return any(pattern.search(t) and c for t, c in secs)


def lint(text):
    meta, body = parse(text)
    desc = (meta or {}).get("description", "")
    name = (meta or {}).get("name", "")
    triggers = trigger_phrases(desc)
    when = WHEN.search(desc)
    what_words = len(QUOTED.sub(" ", desc[: when.start()] if when else desc).split())
    secs = sections(body)
    examples = min(sum(bool(INPUT.match(ln)) for ln in body), sum(bool(OUTPUT.match(ln)) for ln in body))
    secrets = find_secrets(text)
    filler = sorted({m.group(0).lower() for m in FILLER.finditer(desc)})
    n_body = len(body)
    code = fenced(body)
    prose = [desc] + [re.sub(r"`[^`]*`", "", ln) for i, ln in enumerate(body) if i not in code]
    unfilled = UNFILLED.findall("\n".join(prose))
    bad_yaml = yaml_problem(text.splitlines()) if meta is not None else None

    rules = [  # (id, weight, passed, reason, fix)
        ("frontmatter", 5, meta is not None and not bad_yaml, bad_yaml or "no YAML frontmatter",
         "put the value in quotes or a '>' block" if bad_yaml else "start the file with ---, name:, description:, ---"),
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
    if unfilled:  # a penalty big enough to fail the default --min-score, outside the 100 points
        rules.append(("unfilled", 25, False, "template text left in: %s" % ", ".join(sorted(set(unfilled))[:3]),
                      "replace it with real content, or put a parameter in `backticks`"))
    score = max(0, 100 - sum(w for _, w, ok, _, _ in rules if not ok))
    failed = [{"rule": r, "weight": w, "reason": why, "fix": fix} for r, w, ok, why, fix in rules if not ok]
    warnings = ["body is %d lines; aim for under 150 and move detail to references/" % n_body] if 150 < n_body <= 200 else []
    return {"score": score, "failed": failed, "warnings": warnings, "secrets": bool(secrets)}


def report(res):
    print("%s: %d/100 %s" % (res["path"], res["score"], "PASS" if res["passed"] else "FAIL"))
    for f in res["failed"]:
        print("  FAIL %-18s -%-3d %s -> %s" % (f["rule"], f["weight"], f["reason"], f["fix"]))
    for w in res["warnings"]:
        print("  WARN %s" % w)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Lint one or more SKILL.md files")
    ap.add_argument("path", nargs="+", help="SKILL.md, a skill's folder, or a folder of skills")
    ap.add_argument("--json", action="store_true", help="one object for one skill, else {skills, clashes}")
    ap.add_argument("--min-score", type=int, default=80)
    args = ap.parse_args(argv)
    results, owners, unreadable = [], collections.defaultdict(list), False
    for arg in args.path:
        found = find_skills(arg)
        if not found:
            print("no SKILL.md in %s or its subfolders" % arg, file=sys.stderr)
            unreadable = True
        for path in found:
            if any(os.path.abspath(path) == os.path.abspath(r["path"]) for r in results):
                continue
            try:
                with open(path, encoding="utf-8-sig") as fh:
                    text = fh.read()
            except (OSError, UnicodeDecodeError) as e:
                print("cannot read %s: %s" % (path, e), file=sys.stderr)
                unreadable = True
                continue
            res = lint(text)
            res["warnings"] += ["missing file: %s" % n for n in missing_files(text, os.path.dirname(path))]
            res["passed"] = res["score"] >= args.min_score and not res["secrets"]  # a secret fails regardless of score
            res.update(path=path, min_score=args.min_score)
            results.append(res)
            for t in trigger_phrases((parse(text)[0] or {}).get("description", "")):
                owners[t].append(path)
    clashes = [{"phrase": t, "paths": p} for t, p in sorted(owners.items()) if len(p) > 1]
    first = args.path[0]
    single = len(args.path) == 1 and (not os.path.isdir(first) or os.path.isfile(os.path.join(first, "SKILL.md")))
    if args.json:
        if results or not single:
            print(json.dumps(results[0] if single else {"skills": results, "clashes": clashes}, indent=2))
    else:
        for res in results:
            report(res)
        for c in clashes:
            print("CLASH \"%s\" is a trigger of: %s" % (c["phrase"], ", ".join(c["paths"])))
        if not single:
            print("%d of %d skills pass" % (sum(r["passed"] for r in results), len(results)))
    if unreadable:
        return 2
    return 0 if all(r["passed"] for r in results) else 1
