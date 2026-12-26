"""Mine Claude Code transcripts for repeated workflows.

Reads ~/.claude/projects/**.jsonl locally, prints ranked candidates as JSON.
Stdlib only. Nothing leaves the machine. See docs/transcript-format.md in the repo.
"""
import argparse
import collections
import datetime as dt
import glob
import json
import os
import re
import sys
import unicodedata

from .lint_skill import QUOTED, fenced, parse
from .redact import MASK, redact

# ---------------------------------------------------------------- prompts

INJECTED = ("system-reminder|browser_instruction|ide_opened_file|ide_selection|command-name|"
            "command-message|command-args|local-command-stdout|local-command-stderr|"
            "local-command-caveat|task-notification|user-prompt-submit-hook")
TAG_BLOCK = re.compile(r"<(%s)\b[^>]*>[\s\S]*?</\1>" % INJECTED)
PASTE = re.compile(r"<pasted_content\b[^>]*>([\s\S]*?)(?:</pasted_content[^>]*>|$)")
NOISE_PREFIXES = ("[Request interrupted", "Base directory for this skill",
                  "This session is being continued", "Caveat:")


def message_content(o):
    msg = o.get("message")
    return msg.get("content") if isinstance(msg, dict) else None


def prompt_text(o):
    """The user's own words from a `user` line, or None if it is not a real prompt."""
    if o.get("isMeta") or o.get("isCompactSummary") or o.get("isSidechain"):
        return None
    origin = o.get("origin")
    if isinstance(origin, dict) and origin.get("kind", "human") != "human":
        return None
    if origin is None and "promptSource" in o:  # sent by a tool (e.g. security review), not typed
        return None
    content = message_content(o)
    if isinstance(content, str):
        parts = [content]
    elif isinstance(content, list):
        if any(isinstance(b, dict) and b.get("type") == "tool_result" for b in content):
            return None
        parts = [b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text"]
    else:
        return None
    text = TAG_BLOCK.sub("", "\n".join(p for p in parts if isinstance(p, str)))
    pastes = PASTE.findall(text)
    text = PASTE.sub(" ", text).strip()
    if not text and pastes:  # prompt was only a paste: keep its first line as the gist
        text = next((ln.strip() for ln in pastes[0].splitlines() if ln.strip()), "")[:120]
    if not text or text.startswith(NOISE_PREFIXES):
        return None
    return text


COMMAND = re.compile(r"<command-name>\s*(/[\w:.-]+)\s*</command-name>")


def slash_command(o):
    """`/name` if the user ran a custom command or skill. Built-ins (/compact) have no human origin."""
    origin, content = o.get("origin"), message_content(o)
    if not isinstance(origin, dict) or origin.get("kind") != "human" or o.get("isMeta") or o.get("isSidechain"):
        return None
    if isinstance(content, list):
        content = "\n".join(b["text"] for b in content if isinstance(b, dict) and isinstance(b.get("text"), str))
    if not isinstance(content, str) or not content.lstrip().startswith("<command-"):
        return None
    m = COMMAND.search(content)
    return m.group(1) if m else None


STOP = set("""a an the and or but if of to in on for with at by from as is are was were be been being
do does did done doing have has had not no yes ok okay please thanks thank go ahead now then so just
also can could would should will shall may might must you your yours i me my mine we us our it its
this that these those there here all any some more most other into out up down over again let know
want need make sure like get got see what which who whom how why when where than too very only own
same such both each few still even them they their he she his her one two three first next last
via per about after before because while until well really right lets im dont doesnt isnt cant
whats thats claude use using used way new""".split())


def stem(w):
    for suf in ("ing", "ed", "s"):
        if w.endswith(suf) and not w.endswith("ss") and len(w) - len(suf) >= 3:
            w = w[: -len(suf)]
            break
    return w[:-1] if len(w) > 4 and w.endswith("e") else w


GENERIC = {stem(w) for w in "fix bug error issue help update change code test work look try thing file problem broken".split()}


# Scripts written without spaces (Thai, Lao, Japanese, Chinese): compared by character pairs.
NOSPACE = re.compile("[\u0e00-\u0eff\u3040-\u30ff\u3400-\u9fff]+")


def normalize(text):
    """Lowercase content words with secrets, paths, URLs, numbers, hashes and quotes removed."""
    t = redact(text).replace(MASK, " ").lower()
    t = re.sub(r"`[^`]*`|\"[^\"\n]*\"|(?<!\w)'[^'\n]{1,80}'(?!\w)", " ", t)
    # word by word: a \S* regex over the whole text is quadratic on long unbroken strings
    t = " ".join(w for w in t.split() if "/" not in w and "\\" not in w   # paths, URLs
                 and not re.search(r"\S\.[a-z0-9]{1,5}\b", w))              # file names
    t = re.sub(r"\b[0-9a-f]{7,}\b", " ", t)  # hashes
    t = "".join(c if c in "-\u200c" or unicodedata.category(c)[0] in "LM" else " " for c in t)
    words = []
    for w in NOSPACE.sub(lambda m: " %s " % m.group(0), t).split():
        if NOSPACE.match(w):
            words += [w[i:i + 2] for i in range(max(len(w) - 1, 1))]
        elif len(w.lstrip("-")) > 1 and w not in STOP:
            words.append(w.lstrip("-"))
    return words


# ---------------------------------------------------------------- tools

MULTIPLEXERS = set("""git npm pnpm yarn bun npx bunx gh docker docker-compose kubectl cargo go composer
pip pip3 uv poetry make brew terraform helm vercel supabase php python python3 node deno bundle rails
mix dotnet aws gcloud firebase fly flyctl wrangler artisan pytest graphify just task""".split())
SHELL_SKIP = {"cd", "export", "set", "source", ".", "true", "sleep", "echo", "printf", "pushd", "popd", ":"}
PREFIX_SKIP = {"sudo", "env", "time", "nohup", "do", "then", "else", "exec", "command"}
FLAGS_WITH_VALUE = {"-C", "-c", "-f", "-F", "-p", "-w", "--prefix", "--dir", "--cwd", "--filter", "--workspace"}
CONTROL = {"for", "while", "until", "if", "case", "done", "fi", "esac"}
NOISE_TOOLS = {"ToolSearch", "TodoWrite", "AskUserQuestion", "TaskOutput", "TaskStop", "TaskGet",
               "StructuredOutput", "ExitPlanMode", "EnterPlanMode", "ScheduleWakeup", "ListAgents"}
INSPECT = {"Read", "Grep", "Glob", "LS", "WebSearch", "WebFetch"} | {
    "Bash:" + c for c in "cat ls head tail grep rg find wc tree pwd which whence type file stat less diff jq sed awk".split()}
# Steps of almost any coding session: a sequence needs two others to count as a workflow.
EVERYDAY = {"Edit", "Write"} | {"Bash:" + c for c in (
    "python", "python3", "node", "bash", "sh", "zsh", "mkdir", "rm", "cp", "mv", "touch", "chmod", "kill", "pkill",
    "test", "sort", "xargs", "date", "exit", "git add", "git status", "git diff", "git log", "git show", "git branch", "git checkout")}

# Commands too common to show, on their own, that a skill covers a workflow.
SHARED = {"curl", "git commit", "git push", "git pull", "git config", "git fetch", "git remote", "git rev-parse"}


RUNNERS = {"npm", "pnpm", "yarn", "bun", "uv", "poetry", "composer", "deno"}  # `<runner> run <script>`
HEREDOC = re.compile(r"(?<!<)<<-?[ \t]*(['\"]?)([A-Za-z_]\w*)\1([^\n]*)"
                     r"(?:\n(?:[\s\S]*?\n)?[ \t]*\2[ \t]*(?=\n|\)|$)|[\s\S]*$)")
SHELL_TEXT = re.compile(r"\\[\s\S]|'([^']*)'|\"((?:\\[\s\S]|[^\"\\])*)\"|(?<!\S)#[^\n]*")


def _plain(m):
    """Quoted text without spaces or operators keeps its value; any other becomes `_`."""
    if m.group(0)[0] == "\\":
        return " "
    if m.group(0)[0] == "#":
        return ""
    val = m.group(1) if m.group(1) is not None else m.group(2)
    return val if re.fullmatch(r"[\w./:@$=+-]+", val) else "_"


def bash_heads(cmd):
    """`cd x && git add -A && git commit -m ".."` -> [`git add`, `git commit`].

    One entry per chained command; a pipeline counts once, by its first stage that is not just
    printing or inspecting."""
    cmd = HEREDOC.sub(r"\3", cmd)
    n = 1
    while n:  # innermost $(...) first
        cmd, n = re.subn(r"\$\([^()]*\)", "_", cmd)
    cmd = SHELL_TEXT.sub(_plain, re.sub(r"`[^`]*`", "_", cmd))
    out = []
    for pipeline in re.split(r"&&|\|\||[;\n]", cmd):
        heads = [h for h in map(_head, pipeline.split("|")) if h]
        if heads:
            out.append(next((h for h in heads if "Bash:" + h not in INSPECT), heads[0]))
    return collapse(out)


def _head(seg):
    toks = seg.strip(" \t(){}").split()
    while toks and (re.match(r"^\w+=", toks[0]) or toks[0] in PREFIX_SKIP):
        toks.pop(0)
    if toks and toks[0] == "timeout" and len(toks) > 1:
        toks = toks[2:]
    if not toks or toks[0] in SHELL_SKIP or toks[0] in CONTROL:
        return None
    head = os.path.basename(toks[0])
    if head == "_" or not re.fullmatch(r"[\w.+@:-]+", head):
        return None
    if head not in MULTIPLEXERS:
        return head
    subs, rest = [], toks[1:]
    while rest:
        t = rest.pop(0)
        if t in FLAGS_WITH_VALUE:
            rest = rest[1:]
        elif not t.startswith("-"):
            if t == "_" or not re.match(r"^[\w.:@/-]+$", t):
                break
            subs.append(os.path.basename(t))
            if not (len(subs) == 1 and (t == "run" and head in RUNNERS or (head, t) == ("docker", "compose"))):
                break
    return " ".join([head] + subs)


def tool_tokens(block):
    """Sequence tokens for one tool call; a chained Bash command gives several."""
    name, inp = block.get("name"), block.get("input")
    if not isinstance(inp, dict):
        inp = {}
    if not isinstance(name, str) or not name or name in NOISE_TOOLS:
        return []
    if name == "Bash":
        cmd = inp.get("command")
        return ["Bash:" + h for h in bash_heads(redact(cmd))] if isinstance(cmd, str) else []
    if name == "Skill":
        return ["Skill:%s" % inp.get("skill", "?")]
    if name in ("Agent", "Task"):
        return ["Agent:%s" % inp.get("subagent_type", "general")]
    if name in ("MultiEdit", "NotebookEdit"):
        return ["Edit"]
    return [name]


def collapse(seq):
    return [t for i, t in enumerate(seq) if i == 0 or t != seq[i - 1]]


# ---------------------------------------------------------------- loading

def parse_ts(s):
    try:
        d = dt.datetime.fromisoformat(str(s).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=dt.timezone.utc)
    except ValueError:
        return None


def parse_session(path, stats, seen=None):
    """List of turns: one per real prompt, with the tool calls that followed it.

    `seen` holds line uuids from files already read: a forked session starts with a copy of its
    parent's lines, which must not count as a repeat."""
    seen = set() if seen is None else seen
    turns, sid = [], os.path.splitext(os.path.basename(path))[0]
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            stats["lines"] += 1
            try:
                o = json.loads(line)
            except ValueError:
                stats["bad_lines"] += 1
                continue
            if not isinstance(o, dict):
                continue
            uid = o.get("uuid")
            if isinstance(uid, str):
                if uid in seen:
                    continue
                seen.add(uid)
            kind = o.get("type")
            if kind == "user":
                p = prompt_text(o)
                cmd = None if p else slash_command(o)
                if p or cmd:
                    turns.append({"session": sid, "prompt": p or cmd, "command": cmd, "ts": parse_ts(o.get("timestamp")),
                                  "cwd": o["cwd"] if isinstance(o.get("cwd"), str) else "", "tools": [], "commands": [], "files": []})
            elif kind == "assistant" and turns and not o.get("isSidechain"):
                content = message_content(o)
                for b in content if isinstance(content, list) else []:
                    if not isinstance(b, dict) or b.get("type") != "tool_use":
                        continue
                    turns[-1]["tools"] += tool_tokens(b)
                    inp = b.get("input") if isinstance(b.get("input"), dict) else {}
                    if b.get("name") == "Bash" and isinstance(inp.get("command"), str):
                        turns[-1]["commands"].append(inp["command"])
                    if isinstance(inp.get("file_path"), str):
                        turns[-1]["files"].append(inp["file_path"])
    return turns


def encode_cwd(path):
    return re.sub(r"[^A-Za-z0-9]", "-", path)


def project_paths(cwd):
    """cwd, then its parents. Stops below the home directory, which is not part of the project."""
    path = os.path.abspath(os.path.expanduser(cwd))
    home = os.path.expanduser("~")
    yield path
    while True:
        path = os.path.dirname(path)
        if path in (home, os.path.dirname(path)):
            return
        yield path


def project_dir(root, cwd):
    """(transcript dir, project path) for cwd, or for its nearest parent that has transcripts."""
    paths = list(project_paths(cwd))
    for path in paths:
        d = os.path.join(root, encode_cwd(path))
        if glob.glob(os.path.join(glob.escape(d), "*.jsonl")):
            return d, path
    return os.path.join(root, encode_cwd(paths[0])), paths[0]


def session_files(args):
    root = os.path.expanduser(args.root)
    if args.session:
        if os.path.isfile(args.session):
            return [args.session], "session file"
        if args.session == "latest":
            d, path = project_dir(root, args.cwd)
            files = glob.glob(os.path.join(glob.escape(d), "*.jsonl"))
            return sorted(files, key=os.path.getmtime)[-1:], "latest session of " + path
        return glob.glob(os.path.join(root, "*", args.session + ".jsonl")), "session " + args.session
    if args.all:
        dirs, scope = glob.glob(os.path.join(root, "*")), "all projects"
    elif args.project:
        want = encode_cwd(os.path.expanduser(args.project).rstrip("/")).lower()  # dirs are named the same way
        dirs = [d for d in glob.glob(os.path.join(root, "*")) if want in os.path.basename(d).lower()]
        scope = "projects matching '%s'" % args.project
    else:
        d, path = project_dir(root, args.cwd)
        dirs, scope = [d], "project " + path
    return [f for d in dirs for f in glob.glob(os.path.join(glob.escape(d), "*.jsonl"))], scope


# ---------------------------------------------------------------- candidates

def jaccard(a, b):
    return len(a & b) / len(a | b) if a or b else 0.0


def cluster_prompts(turns, threshold):
    """Greedy clustering on token Jaccard against each cluster's seed prompt."""
    # ponytail: O(prompts x clusters); fine for thousands of prompts, use MinHash past ~50k.
    clusters = []
    for i, t in enumerate(turns):
        toks = set() if t.get("command") else {stem(w) for w in normalize(t["prompt"])}
        if len(toks) < 2:
            continue
        best = max(clusters, key=lambda c: jaccard(toks, c[0]), default=None)
        if best is not None and jaccard(toks, best[0]) >= threshold:
            best[1].append(i)
        else:
            clusters.append((toks, [i]))
    return [members for _, members in clusters]


def repeated_ngrams(turns, min_count, min_sessions, lo=3, hi=8):
    """Tool n-grams over each session's whole sequence -> {gram: [turn index where it starts]}."""
    seqs = collections.defaultdict(list)  # session -> [(token, turn index)], exploration dropped
    for i, t in enumerate(turns):
        for tok in t["tools"]:
            if tok in INSPECT:
                continue
            if not seqs[t["session"]] or seqs[t["session"]][-1][0] != tok:
                seqs[t["session"]].append((tok, i))
    hits = collections.defaultdict(list)
    for seq in seqs.values():
        toks = [s[0] for s in seq]
        for n in range(lo, hi + 1):
            for j in range(len(toks) - n + 1):
                g = tuple(toks[j:j + n])
                if len(set(g)) < 2:
                    continue
                hits[g].append(seq[j][1])
    keep = {g: v for g, v in hits.items()
            if len(v) >= min_count and len({turns[i]["session"] for i in v}) >= min_sessions}
    out = {}
    for g in sorted(keep, key=len, reverse=True):  # drop sub-grams that add nothing over a longer one
        key = "\0" + "\0".join(g) + "\0"
        if any(len(keep[h]) >= len(keep[g]) and key in "\0" + "\0".join(h) + "\0" for h in out):
            continue
        out[g] = keep[g]
    return out


def consensus(seqs):
    """Action steps present in at least half the runs, in the order of the most typical run.

    Exploration (Read, cat, ls, ...) dominates real sessions and hides the workflow, so it is
    dropped unless a run has nothing else."""
    seqs = [collapse([t for t in s if t not in INSPECT] or s) for s in seqs if s]
    if not seqs:
        return []
    df = collections.Counter(t for s in seqs for t in set(s))
    common = {t for t, c in df.items() if c * 2 >= len(seqs)}
    base = max(seqs, key=lambda s: sum(t in common for t in s))
    return collapse([t for t in base if t in common])[:15]


def file_pattern(path, cwd):
    if path.startswith(("/tmp", "/private/tmp", "/var/folders")):
        return None
    if cwd and path.startswith(cwd.rstrip("/") + "/"):
        path = path[len(cwd.rstrip("/")) + 1:]
    else:
        path = path.replace(os.path.expanduser("~"), "~", 1)
    d, ext = os.path.dirname(path), os.path.splitext(path)[1]
    d = "/".join(d.split("/")[:3])
    return "%s/*%s" % (d, ext) if d else "*" + (ext or os.path.basename(path))


def strip_cd(cmd):
    """Drop leading `cd dir &&` and `VAR=value;` set-up so the real command comes first."""
    return re.sub(r"^(\s*(cd\s+\S+|\w+=\S*)\s*(&&|;|\n)\s*)+", "", cmd).strip()


def build(idx, turns, gram, now):
    sel = [turns[i] for i in sorted(set(idx))]  # a sequence can start twice in one turn
    sessions = sorted({t["session"] for t in sel})
    seq = list(gram) if gram else consensus([t["tools"] for t in sel])
    words, first = collections.Counter(), {}
    for t in sel:
        ws = normalize(t["prompt"])
        words.update(set(ws))
        for w in ws:
            first.setdefault(w, len(first))
    ranked = sorted(words, key=lambda w: (-words[w], first[w]))[:4]  # ties keep prompt word order
    title_words = [w for w in ranked if words[w] > 1 or len(sel) == 1] or \
        [s.split(":", 1)[-1] for s in seq if s not in INSPECT][:3]
    stamps = [t["ts"] for t in sel if t["ts"]]
    last = max(stamps) if stamps else None
    age = (now - last).total_seconds() / 86400 if last else 365
    actions = [s for s in seq if s not in INSPECT]
    if gram:
        generic = len(set(actions) - EVERYDAY) < 2
    else:
        generic = not actions or {stem(w) for w in title_words} <= GENERIC
    # distinct sessions, not occurrences: an edit/run loop repeats many times within one session
    score = len(sessions) * min(max(len(seq), 1), 8) * 0.5 ** (age / 30) * (0.3 if generic else 1.0)
    prompts, seen = [], set()
    for t in sorted(sel, key=lambda t: t["ts"] or now, reverse=True):
        p = redact(" ".join(t["prompt"].split()))[:300]
        if p.lower() not in seen:
            seen.add(p.lower())
            prompts.append(p)
    title = " ".join(title_words)
    if NOSPACE.search(title):  # character pairs are not readable as a title
        title = prompts[0][:60]
    cmds = collections.Counter(redact(strip_cd(c))[:200] for t in sel for c in t["commands"])
    files = collections.Counter(filter(None, (file_pattern(f, t["cwd"]) for t in sel for f in t["files"])))
    return {
        "title_guess": title or "untitled workflow",
        "source": "tool-sequence" if gram else "prompt-cluster",
        "count": len(idx),
        "sessions": sessions,
        "example_prompts": prompts[:3],
        "typical_tool_sequence": seq,
        "commands_seen": [c for c, _ in cmds.most_common(5)],
        "files_touched_patterns": [f for f, _ in files.most_common(5)],
        "last_seen": last.date().isoformat() if last else None,
        "generic": generic,
        "score": round(score, 2),
        "_turns": set(idx),
        "_cwds": {t["cwd"] for t in sel},  # main() turns this into existing_skills
    }


# Same-intent pairs in real transcripts scored 0.25-0.40: real prompts are long and carry extra
# instructions, so the 0.6 the plan assumed never matched.
DEFAULT_THRESHOLD = 0.4


def mine(turns, min_count=3, top=10, threshold=DEFAULT_THRESHOLD, min_sessions=2, now=None):
    now = now or dt.datetime.now(dt.timezone.utc)
    cands = [build(m, turns, None, now) for m in cluster_prompts(turns, threshold)
             if len(m) >= min_count and len({turns[i]["session"] for i in m}) >= min_sessions]
    cands += [build(v, turns, g, now) for g, v in repeated_ngrams(turns, min_count, min_sessions).items()]
    cands.sort(key=lambda c: c["score"], reverse=True)
    out = []
    for c in cands:  # drop candidates mostly covering the same turns as a better one
        if any(len(c["_turns"] & o["_turns"]) > 0.5 * min(len(c["_turns"]), len(o["_turns"])) for o in out):
            continue
        out.append(c)
    for n, c in enumerate(out[:top], 1):
        c["id"] = "c%d" % n
        del c["_turns"]
    return out[:top]


def whole_session(turns, now):
    """`--session` mode: the session itself is the candidate, no repetition needed."""
    c = build(range(len(turns)), turns, None, now)
    c.update(id="c1", source="session", typical_tool_sequence=collapse([x for t in turns for x in t["tools"]])[:40],
             example_prompts=[redact(" ".join(t["prompt"].split()))[:300] for t in turns[:3]])
    del c["_turns"]
    return [c]


def slash_commands(turns, min_count):
    """Custom commands the user ran min_count+ times, most used first."""
    runs = collections.defaultdict(list)
    for t in turns:
        if t.get("command"):
            runs[t["command"]].append(t)
    out = [{"command": c, "count": len(ts), "sessions": len({t["session"] for t in ts}),
            "last_seen": max((t["ts"].date().isoformat() for t in ts if t["ts"]), default=None)}
           for c, ts in runs.items() if len(ts) >= min_count]
    return sorted(out, key=lambda c: (-c["count"], c["command"]))


def installed_skills(config, cwds):
    """Personal, plugin and project skills as dicts: name, where, path, plus

    `_phrases`: a word set for the name and for each quoted trigger phrase
    `_text`, `_code`: the whole file, and only its code blocks and `inline code`
    `_cwds`: the session directories a project skill is available in, None for everywhere"""
    found = {}  # path -> (where, cwds)
    for f in glob.glob(os.path.join(glob.escape(config), "skills", "*", "SKILL.md")):
        found[f] = ("personal", None)
    plugins, newest = os.path.join(glob.escape(config), "plugins"), {}
    # cache/<marketplace>/<plugin>/<version>/skills/<skill>/SKILL.md, and for plugins synced from
    # the user's account synced/<account>/<plugin>[~g<copy>]/skills/<skill>/SKILL.md
    for f in (glob.glob(os.path.join(plugins, "cache", "*", "*", "*", "skills", "*", "SKILL.md"))
              + glob.glob(os.path.join(plugins, "synced", "*", "*", "skills", "*", "SKILL.md"))):
        parts = os.path.relpath(f, os.path.join(config, "plugins")).split(os.sep)
        key = (*parts[:2], re.sub(r"~g\d+$", "", parts[2]), parts[-2])
        if key not in newest or os.path.getmtime(f) > os.path.getmtime(newest[key]):
            newest[key] = f  # old versions and copies stay on disk
    found.update((f, ("plugin", None)) for f in newest.values())
    for cwd in filter(None, cwds):
        for p in project_paths(cwd):
            for f in glob.glob(os.path.join(glob.escape(p), ".claude", "skills", "*", "SKILL.md")):
                where, dirs = found.setdefault(f, ("project", set()))
                if where == "project":
                    dirs.add(cwd)
    skills = []
    for f, (where, dirs) in found.items():
        try:
            with open(f, encoding="utf-8-sig", errors="replace") as fh:
                text = fh.read()
        except OSError:
            continue
        meta, body = parse(text)
        meta, code = meta or {}, fenced(body)
        name = meta.get("name") or os.path.basename(os.path.dirname(f))
        phrases = [name.replace("-", " ")] + [next(g for g in m.groups() if g)
                                              for m in QUOTED.finditer(meta.get("description", ""))]
        sets = [{stem(w) for w in normalize(p)} for p in phrases]
        skills.append({"name": name, "where": where, "path": f, "_cwds": dirs, "_text": " ".join(text.split()),
                       "_code": "\n".join([body[i] for i in sorted(code)] + re.findall(r"`[^`\n]+`", text)),
                       "_phrases": [x for x in sets if len(x) >= 2]})
    return sorted(skills, key=lambda k: (k["name"], k["where"], k["path"]))


def mentions(step, skill):
    """Is this command in the skill's text? One-word commands (`go`, `date`) must be in its code."""
    text = skill["_text"] if " " in step else skill["_code"]
    # the plain check first: it is far faster and rules out most of the hundreds of plugin skills
    return step in text and re.search(r"(?<![\w-])" + re.escape(step) + r"(?![\w-])", text)


def matching_skills(cand, cwds, skills):
    """Skills usable in cwds that may already cover the candidate.

    match "words": all words of its name or of one trigger phrase are in at least half of the example prompts.
    match "commands": its text has 2+ of the workflow's commands and more than half of them, at least one
    of which is not a command that all kinds of workflows share."""
    prompts = [{stem(w) for w in normalize(p)} for p in cand["example_prompts"]]
    steps = {t[5:] for t in cand["typical_tool_sequence"] if t.startswith("Bash:") and t not in INSPECT | EVERYDAY}
    out = []
    for s in skills:
        if s["_cwds"] is not None and not s["_cwds"] & cwds:
            continue
        if prompts and 2 * sum(any(ph <= p for ph in s["_phrases"]) for p in prompts) >= len(prompts):
            match = "words"
        else:
            hits = {t for t in steps if mentions(t, s)}
            if len(hits) < 2 or 2 * len(hits) <= len(steps) or hits <= SHARED:
                continue
            match = "commands"
        out.append({"name": s["name"], "where": s["where"], "path": s["path"], "match": match})
    return sorted(out, key=lambda s: s["match"] != "words")  # surer matches first


def table(report):
    """The report as text for people: one row per workflow, then slash commands and warnings."""
    def width(s):  # Chinese, Japanese and Korean characters take two columns, combining marks none
        return sum(0 if unicodedata.combining(c) else 2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in s)

    def rows(head, body):
        cells = [head] + [[str(x) for x in r] for r in body]
        wide = [max(width(r[i]) for r in cells) for i in range(len(head))]
        return ["  ".join(c + " " * (w - width(c)) for c, w in zip(r, wide)).rstrip() for r in cells]

    since = ", last %d days" % report["since_days"] if report["since_days"] else ""
    out = ["%s%s (sessions: %d, prompts: %d)" % (report["scope"], since, report["sessions_scanned"], report["prompts_scanned"])]
    if report["candidates"]:
        out += [""] + rows(["#", "workflow", "sessions", "last seen", "existing skill"], [
            [n, c["title_guess"][:40] + (" (weak)" if c["generic"] else ""), len(c["sessions"]), c["last_seen"] or "-",
             ", ".join(s["name"] + ("?" if s["match"] == "commands" else "") for s in c["existing_skills"][:3]) or "-"]
            for n, c in enumerate(report["candidates"], 1)])
        if any(s["match"] == "commands" for c in report["candidates"] for s in c["existing_skills"][:3]):
            out += ["", "? = only uses similar commands"]
    if report["slash_commands"]:
        out += [""] + rows(["command", "runs", "sessions", "last seen"], [
            [c["command"], c["count"], c["sessions"], c["last_seen"] or "-"] for c in report["slash_commands"]])
    return "\n".join(out + [""] * bool(report["warnings"]) + ["note: " + w for w in report["warnings"]])


def parse_since(s):
    m = re.fullmatch(r"(\d+)([dwm]?)", s.strip())
    if not m:
        raise argparse.ArgumentTypeError("use e.g. 60d, 8w, 3m or 0 for no limit")
    return int(m.group(1)) * {"": 1, "d": 1, "w": 7, "m": 30}[m.group(2)]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--root", default=os.path.join(os.environ.get("CLAUDE_CONFIG_DIR") or "~/.claude", "projects"),
                    help="transcript directory (default: %(default)s)")
    ap.add_argument("--since", type=parse_since, default=60, help="e.g. 60d, 8w; 0 = all time")
    ap.add_argument("--project", help="mine projects whose path contains this text")
    ap.add_argument("--all", action="store_true", help="mine every project, not just the current one")
    ap.add_argument("--session", help="'latest', a session id or a .jsonl path: mine that session only")
    ap.add_argument("--cwd", default=os.getcwd(), help="project directory for the default scope")
    ap.add_argument("--min-count", type=int, default=3)
    ap.add_argument("--top", type=int, default=10)
    ap.add_argument("--table", action="store_true", help="print a table for reading instead of JSON")
    ap.add_argument("--threshold", type=float, default=DEFAULT_THRESHOLD,
                    help="prompt similarity (word Jaccard, 0-1) needed to cluster; lower = looser")
    args = ap.parse_args(argv)

    files, scope = session_files(args)
    now = dt.datetime.now(dt.timezone.utc)
    cutoff = now - dt.timedelta(days=args.since) if args.since and not args.session else None
    stats = collections.Counter()
    turns, sessions, seen = [], 0, set()
    for f in sorted(files):
        try:
            if cutoff and dt.datetime.fromtimestamp(os.path.getmtime(f), dt.timezone.utc) < cutoff:
                continue
            ts = parse_session(f, stats, seen)
        except OSError as e:
            stats["unreadable_files"] += 1
            print("skip %s: %s" % (f, e), file=sys.stderr)
            continue
        sessions += 1
        turns += [t for t in ts if not cutoff or (t["ts"] or now) >= cutoff]

    report = {"scope": scope, "since_days": 0 if args.session else args.since, "sessions_scanned": sessions,
              "prompts_scanned": sum(not t["command"] for t in turns), "lines_read": stats["lines"],
              "bad_lines": stats["bad_lines"], "candidates": [],
              "slash_commands": slash_commands(turns, args.min_count), "warnings": []}
    if not sessions:
        report["error"] = "no transcripts found for %s under %s (try --all or --since 0)" % (scope, args.root)
        print(report["error"] if args.table else json.dumps(report, indent=2))
        return 2
    if stats["lines"] and not turns:
        report["warnings"].append("transcripts were read but no prompts were recognised: "
                                  "the transcript format may have changed (see docs/transcript-format.md in the skill-recorder repo)")
    if args.session:
        report["candidates"] = whole_session(turns, now) if turns else []
    else:
        report["candidates"] = mine(turns, args.min_count, args.top, args.threshold, now=now)
        if turns and not report["candidates"]:
            report["warnings"].append(
                "no workflow repeated %d+ times across 2+ sessions (threshold %.2f); try --min-count 2, "
                "--threshold 0.3, --since 0, --all, or --session latest" % (args.min_count, args.threshold))
    config = os.path.dirname(os.path.abspath(os.path.expanduser(args.root)))
    skills = installed_skills(config, {t["cwd"] for t in turns})
    for c in report["candidates"]:
        c["existing_skills"] = matching_skills(c, c.pop("_cwds"), skills)
    print(table(report) if args.table else json.dumps(report, indent=2))
    return 0

