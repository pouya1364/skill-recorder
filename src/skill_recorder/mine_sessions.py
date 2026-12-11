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

from .redact import redact

# ---------------------------------------------------------------- prompts

INJECTED = ("system-reminder|browser_instruction|ide_opened_file|ide_selection|command-name|"
            "command-message|command-args|local-command-stdout|local-command-stderr|"
            "local-command-caveat|task-notification|user-prompt-submit-hook")
TAG_BLOCK = re.compile(r"<(%s)\b[^>]*>[\s\S]*?</\1>" % INJECTED)
PASTE = re.compile(r"<pasted_content\b[^>]*>([\s\S]*?)(?:</pasted_content[^>]*>|$)")
NOISE_PREFIXES = ("[Request interrupted", "Base directory for this skill",
                  "This session is being continued", "Caveat:")


def prompt_text(o):
    """The user's own words from a `user` line, or None if it is not a real prompt."""
    if o.get("isMeta") or o.get("isCompactSummary") or o.get("isSidechain"):
        return None
    origin = o.get("origin")
    if isinstance(origin, dict) and origin.get("kind", "human") != "human":
        return None
    if origin is None and "promptSource" in o:  # sent by a tool (e.g. security review), not typed
        return None
    content = (o.get("message") or {}).get("content")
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


def normalize(text):
    """Lowercase content words with paths, URLs, numbers, hashes and quotes removed."""
    t = text.lower()
    t = re.sub(r"https?://\S+", " ", t)
    t = re.sub(r"`[^`]*`|\"[^\"\n]*\"|(?<!\w)'[^'\n]{1,80}'(?!\w)", " ", t)
    t = re.sub(r"\S*[/\\]\S*", " ", t)          # paths
    t = re.sub(r"\S+\.[a-z0-9]{1,5}\b", " ", t)  # file names
    t = re.sub(r"\b[0-9a-f]{7,}\b|\d+", " ", t)  # hashes, numbers, versions
    return [w for w in re.findall(r"[a-z][a-z-]+", t) if w.strip("-") and w not in STOP]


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


def bash_head(cmd):
    """`cd x && git commit -m ..` -> `git commit`. None if nothing meaningful."""
    cmd = re.sub(r"\$\([^()]*\)|`[^`]*`", "X", cmd)
    for seg in re.split(r"&&|\|\||[;|\n]", cmd):
        toks = seg.split()
        while toks and (re.match(r"^\w+=", toks[0]) or toks[0] in PREFIX_SKIP):
            toks.pop(0)
        if toks and toks[0] == "timeout" and len(toks) > 1:
            toks = toks[2:]
        if not toks or toks[0] in SHELL_SKIP or toks[0] in CONTROL or toks[0].startswith(("#", "(", "{", "[")):
            continue
        head = os.path.basename(toks[0])
        if head in MULTIPLEXERS:
            rest, sub = toks[1:], None
            while rest and sub is None:
                t = rest.pop(0)
                if t in FLAGS_WITH_VALUE:
                    rest = rest[1:]
                elif not t.startswith("-"):
                    sub = t
            if sub and re.match(r"^[\w.:@/-]+$", sub):
                return "%s %s" % (head, os.path.basename(sub))
        return head
    return None


def tool_token(block):
    name, inp = block.get("name") or "", block.get("input") or {}
    if not isinstance(inp, dict):
        inp = {}
    if name in NOISE_TOOLS or not name:
        return None
    if name == "Bash":
        head = bash_head(inp.get("command") or "")
        return "Bash:" + head if head else None
    if name == "Skill":
        return "Skill:%s" % inp.get("skill", "?")
    if name in ("Agent", "Task"):
        return "Agent:%s" % inp.get("subagent_type", "general")
    if name in ("MultiEdit", "NotebookEdit"):
        return "Edit"
    return name


def collapse(seq):
    return [t for i, t in enumerate(seq) if i == 0 or t != seq[i - 1]]


# ---------------------------------------------------------------- loading

def parse_ts(s):
    try:
        d = dt.datetime.fromisoformat(str(s).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=dt.timezone.utc)
    except ValueError:
        return None


def parse_session(path, stats):
    """List of turns: one per real prompt, with the tool calls that followed it."""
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
            kind = o.get("type")
            if kind == "user":
                p = prompt_text(o)
                if p:
                    turns.append({"session": sid, "prompt": p, "ts": parse_ts(o.get("timestamp")),
                                  "cwd": o.get("cwd") or "", "tools": [], "commands": [], "files": []})
            elif kind == "assistant" and turns and not o.get("isSidechain"):
                content = (o.get("message") or {}).get("content")
                for b in content if isinstance(content, list) else []:
                    if not isinstance(b, dict) or b.get("type") != "tool_use":
                        continue
                    tok = tool_token(b)
                    if tok:
                        turns[-1]["tools"].append(tok)
                    inp = b.get("input") if isinstance(b.get("input"), dict) else {}
                    if b.get("name") == "Bash" and inp.get("command"):
                        turns[-1]["commands"].append(inp["command"])
                    if inp.get("file_path"):
                        turns[-1]["files"].append(inp["file_path"])
    return turns


def encode_cwd(path):
    return re.sub(r"[^A-Za-z0-9]", "-", path)


def session_files(args):
    root = os.path.expanduser(args.root)
    if args.session:
        if os.path.isfile(args.session):
            return [args.session], "session file"
        if args.session == "latest":
            files = glob.glob(os.path.join(root, encode_cwd(args.cwd), "*.jsonl"))
            return sorted(files, key=os.path.getmtime)[-1:], "latest session of " + args.cwd
        return glob.glob(os.path.join(root, "*", args.session + ".jsonl")), "session " + args.session
    if args.all:
        dirs, scope = glob.glob(os.path.join(root, "*")), "all projects"
    elif args.project:
        dirs = [d for d in glob.glob(os.path.join(root, "*")) if args.project.lower() in os.path.basename(d).lower()]
        scope = "projects matching '%s'" % args.project
    else:
        dirs, scope = [os.path.join(root, encode_cwd(args.cwd))], "project " + args.cwd
    return [f for d in dirs for f in glob.glob(os.path.join(d, "*.jsonl"))], scope


# ---------------------------------------------------------------- candidates

def jaccard(a, b):
    return len(a & b) / len(a | b) if a or b else 0.0


def cluster_prompts(turns, threshold):
    """Greedy clustering on token Jaccard against each cluster's seed prompt."""
    # ponytail: O(prompts x clusters); fine for thousands of prompts, use MinHash past ~50k.
    clusters = []
    for i, t in enumerate(turns):
        toks = {stem(w) for w in normalize(t["prompt"])}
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
    sel = [turns[i] for i in idx]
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
    generic = not actions or {stem(w) for w in title_words} <= GENERIC
    score = len(idx) * min(max(len(seq), 1), 8) * 0.5 ** (age / 30) * (0.3 if generic else 1.0)
    prompts, seen = [], set()
    for t in sorted(sel, key=lambda t: t["ts"] or now, reverse=True):
        p = redact(" ".join(t["prompt"].split()))[:300]
        if p.lower() not in seen:
            seen.add(p.lower())
            prompts.append(p)
    cmds = collections.Counter(redact(strip_cd(c))[:200] for t in sel for c in t["commands"])
    files = collections.Counter(filter(None, (file_pattern(f, t["cwd"]) for t in sel for f in t["files"])))
    return {
        "title_guess": " ".join(title_words) or "untitled workflow",
        "source": "tool-sequence" if gram else "prompt-cluster",
        "count": len(idx),
        "sessions": sorted({t["session"] for t in sel}),
        "example_prompts": prompts[:3],
        "typical_tool_sequence": seq,
        "commands_seen": [c for c, _ in cmds.most_common(5)],
        "files_touched_patterns": [f for f, _ in files.most_common(5)],
        "last_seen": last.date().isoformat() if last else None,
        "generic": generic,
        "score": round(score, 2),
        "_turns": set(idx),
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


def parse_since(s):
    m = re.fullmatch(r"(\d+)([dwm]?)", s.strip())
    if not m:
        raise argparse.ArgumentTypeError("use e.g. 60d, 8w, 3m or 0 for no limit")
    return int(m.group(1)) * {"": 1, "d": 1, "w": 7, "m": 30}[m.group(2)]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--root", default="~/.claude/projects")
    ap.add_argument("--since", type=parse_since, default=60, help="e.g. 60d, 8w; 0 = all time")
    ap.add_argument("--project", help="mine project dirs whose name contains this text")
    ap.add_argument("--all", action="store_true", help="mine every project, not just the current one")
    ap.add_argument("--session", help="'latest', a session id or a .jsonl path: mine that session only")
    ap.add_argument("--cwd", default=os.getcwd(), help="project directory for the default scope")
    ap.add_argument("--min-count", type=int, default=3)
    ap.add_argument("--top", type=int, default=10)
    ap.add_argument("--threshold", type=float, default=DEFAULT_THRESHOLD,
                    help="prompt similarity (word Jaccard, 0-1) needed to cluster; lower = looser")
    args = ap.parse_args(argv)

    files, scope = session_files(args)
    now = dt.datetime.now(dt.timezone.utc)
    cutoff = now - dt.timedelta(days=args.since) if args.since and not args.session else None
    stats = collections.Counter()
    turns, sessions = [], 0
    for f in files:
        if cutoff and dt.datetime.fromtimestamp(os.path.getmtime(f), dt.timezone.utc) < cutoff:
            continue
        try:
            ts = parse_session(f, stats)
        except OSError as e:
            stats["unreadable_files"] += 1
            print("skip %s: %s" % (f, e), file=sys.stderr)
            continue
        sessions += 1
        turns += [t for t in ts if not cutoff or (t["ts"] or now) >= cutoff]

    report = {"scope": scope, "since_days": args.since, "sessions_scanned": sessions,
              "prompts_scanned": len(turns), "lines_read": stats["lines"],
              "bad_lines": stats["bad_lines"], "candidates": [], "warnings": []}
    if not sessions:
        report["error"] = "no transcripts found for %s under %s (try --all or --since 0)" % (scope, args.root)
        print(json.dumps(report, indent=2))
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
    print(json.dumps(report, indent=2))
    return 0

