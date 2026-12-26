import contextlib
import datetime as dt
import io
import json
import os
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from skill_recorder import mine_sessions as ms  # noqa: E402
from skill_recorder.redact import find_secrets, redact  # noqa: E402

CWD = "/work/shop-app"
NOW = dt.datetime.now(dt.timezone.utc)

# Fake secrets, assembled at runtime so secret scanners (GitGuardian, the plugin directory)
# never see a token-shaped literal in the source.
FAKE_GH = "ghp" + "_" + "x1Y2" * 9
FAKE_ANT = "sk-" + "ant-api03-" + "q7W8" * 5
FAKE_OPENAI = "sk-" + "f4K5" * 6
FAKE_PASSWORD = "hun" + "ter2" * 3
FAKE_SHORT = "ab" + "12"
FAKE_WORDS = "correct" + "horsebattery"  # letters only: digits would hide it from titles
FAKE_BEARER = "z9" * 14
FAKE_AWS = "AK" + "IA" + "QWERTYUIOPASDFGH"


def ts(days_ago, minute=0):
    return (NOW - dt.timedelta(days=days_ago, minutes=-minute)).isoformat().replace("+00:00", "Z")


def human(text, t, extra_blocks=()):
    blocks = [{"type": "text", "text": b} for b in extra_blocks] + [{"type": "text", "text": text}]
    return {"type": "user", "origin": {"kind": "human"}, "promptSource": "sdk", "isSidechain": False,
            "timestamp": t, "cwd": CWD, "sessionId": "x", "message": {"role": "user", "content": blocks}}


def tool(name, t, **inp):
    return {"type": "assistant", "isSidechain": False, "timestamp": t, "cwd": CWD,
            "message": {"role": "assistant", "content": [{"type": "tool_use", "id": "t", "name": name, "input": inp}]}}


def result(t):
    return {"type": "user", "timestamp": t, "toolUseResult": {}, "sourceToolAssistantUUID": "u",
            "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t", "content": "ok"}]}}


DEPLOY_PROMPTS = [
    "deploy the shop app to staging and run the smoke test",
    "deploy shop app to staging then run smoke test please",
    "ok deploy the shop app to staging, run the smoke test after",
    "deploy shop app staging and run smoke test with token " + FAKE_GH,
]


def deploy_session(i, days_ago):
    t = lambda m: ts(days_ago, m)  # noqa: E731
    return [
        {"type": "ai-title", "aiTitle": "Deploy", "sessionId": "s"},
        human(DEPLOY_PROMPTS[i], t(0), extra_blocks=["<browser_instruction>Chrome tools blah</browser_instruction>"]),
        tool("Read", t(1), file_path=CWD + "/deploy/config.yml"),
        result(t(1)),
        tool("Bash", t(2), command="cd %s && npm run build" % CWD),
        tool("Bash", t(3), command="API_KEY=%s ./scripts/deploy.sh staging" % FAKE_ANT),
        tool("Bash", t(4), command="./scripts/smoke.sh staging"),
        tool("Edit", t(5), file_path=CWD + "/CHANGELOG.md", old_string="a", new_string="b"),
        {"type": "user", "isMeta": True, "timestamp": t(6), "message": {"content": "Base directory for this skill: /x"}},
    ]


NOISE = [
    ["explain how the payment webhook retries work", "Read", "Grep"],
    ["rename the cart component to basket", "Edit", "Bash:pnpm test"],
    ["write a blog post about our launch", "Write"],
]


def noise_session(i):
    prompt, *tools = NOISE[i]
    lines = [human(prompt, ts(2, 0))]
    for n, name in enumerate(tools):
        if name.startswith("Bash:"):
            lines.append(tool("Bash", ts(2, n + 1), command=name[5:]))
        else:
            lines.append(tool(name, ts(2, n + 1), file_path=CWD + "/src/a.ts"))
    return lines


class MinerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.root = cls.tmp.name
        proj = os.path.join(cls.root, ms.encode_cwd(CWD))
        os.makedirs(os.path.join(proj, "d3", "subagents"))

        def write(name, lines, raw_tail=""):
            with open(os.path.join(proj, name), "w") as fh:
                fh.write("\n".join(json.dumps(x) for x in lines) + "\n" + raw_tail)

        for i, days in enumerate([1, 5, 10, 20]):
            write("d%d.jsonl" % i, deploy_session(i, days))
        for i in range(len(NOISE)):
            write("n%d.jsonl" % i, noise_session(i))
        # one file with every kind of non-prompt user line, an unknown type and a broken line
        write("weird.jsonl", [
            {"type": "brand-new-line-type", "payload": {"x": 1}},
            {"type": "user", "origin": {"kind": "task-notification"}, "timestamp": ts(1),
             "message": {"content": "<task-notification>deploy staging smoke test done</task-notification>"}},
            {"type": "user", "isCompactSummary": True, "timestamp": ts(1),
             "message": {"content": "This session is being continued from a previous conversation"}},
            {"type": "user", "promptSource": "sdk", "timestamp": ts(1),
             "message": {"content": "Review this change for security vulnerabilities."}},
            {"type": "user", "timestamp": ts(1), "message": {"content": "[Request interrupted by user]"}},
            {"type": "user", "timestamp": ts(1),
             "message": {"content": "<command-name>/compact</command-name><command-message>compact</command-message>"}},
            {"type": "assistant", "message": "not-a-dict"},
            "just a string",
        ], raw_tail="{this is not json\n")
        # sub-agent transcript: prompt written by Claude, must be ignored
        with open(os.path.join(proj, "d3", "subagents", "agent-1.jsonl"), "w") as fh:
            fh.write(json.dumps(dict(human("deploy the shop app to staging and run the smoke test", ts(1)),
                                     isSidechain=True)) + "\n")
        cls.code, cls.out = cls.run_main("--root", cls.root, "--cwd", CWD)
        cls.report = json.loads(cls.out)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    @staticmethod
    def run_main(*argv):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()):
            code = ms.main(list(argv))
        return code, buf.getvalue()

    def test_planted_workflow_ranks_first(self):
        top = self.report["candidates"][0]
        self.assertEqual(top["count"], 4)
        self.assertEqual(len(top["sessions"]), 4)
        self.assertIn("deploy", top["title_guess"])
        for step in ("Bash:npm run build", "Bash:deploy.sh", "Bash:smoke.sh"):
            self.assertIn(step, top["typical_tool_sequence"])
        self.assertEqual(top["last_seen"], (NOW - dt.timedelta(days=1)).date().isoformat())
        self.assertTrue(any("CHANGELOG" in f or "*.md" in f for f in top["files_touched_patterns"]))

    def test_secrets_never_printed(self):
        self.assertNotIn(FAKE_GH, self.out)
        self.assertNotIn(FAKE_ANT, self.out)
        self.assertIn("[REDACTED]", self.out)

    def test_noise_and_injected_text_ignored(self):
        self.assertEqual(self.report["prompts_scanned"], 4 + len(NOISE))  # no meta/notification/subagent
        self.assertEqual(self.report["bad_lines"], 1)
        for c in self.report["candidates"]:
            for p in c["example_prompts"]:
                self.assertNotIn("browser_instruction", p)
                self.assertNotIn("Chrome tools", p)
        self.assertFalse(any(c["count"] < 3 for c in self.report["candidates"]))

    def test_no_transcripts_exit_2(self):
        code, out = self.run_main("--root", self.root, "--cwd", "/nowhere")
        self.assertEqual(code, 2)
        self.assertIn("no transcripts found", json.loads(out)["error"])

    def test_since_filters_old_sessions(self):
        _, out = self.run_main("--root", self.root, "--cwd", CWD, "--since", "7d")
        self.assertFalse(any(c["count"] >= 4 for c in json.loads(out)["candidates"]))

    def test_single_session_mode(self):
        path = os.path.join(self.root, ms.encode_cwd(CWD), "d0.jsonl")
        code, out = self.run_main("--root", self.root, "--session", path)
        cand = json.loads(out)["candidates"]
        self.assertEqual((code, len(cand), cand[0]["source"]), (0, 1, "session"))
        self.assertIn("Bash:deploy.sh", cand[0]["typical_tool_sequence"])

    def test_table(self):
        code, out = self.run_main("--root", self.root, "--cwd", CWD, "--table")
        lines = out.splitlines()
        self.assertEqual(code, 0)
        self.assertIn("last 60 days (sessions: 8, prompts: 7)", lines[0])
        self.assertRegex(lines[2], r"^#  workflow +sessions  last seen +existing skill$")
        self.assertRegex(lines[3], r"^1  .*deploy.* 4 +%s  -$" % (NOW - dt.timedelta(days=1)).date().isoformat())
        self.assertNotIn(FAKE_GH, out)
        code, out = self.run_main("--root", self.root, "--cwd", "/nowhere", "--table")
        self.assertEqual((code, out.startswith("no transcripts found")), (2, True))

    def test_table_details(self):
        cand = {"title_guess": "デプロイ", "generic": True, "sessions": ["a"], "last_seen": None,
                "existing_skills": [{"name": "x", "match": "words"}, {"name": "y", "match": "commands"}]}
        rep = {"scope": "s", "since_days": 0, "sessions_scanned": 1, "prompts_scanned": 2, "candidates": [cand],
               "slash_commands": [{"command": "/ship", "count": 3, "sessions": 2, "last_seen": "2026-12-01"}], "warnings": ["w"]}
        self.assertEqual(ms.table(rep).splitlines(), [
            "s (sessions: 1, prompts: 2)", "",
            "#  workflow         sessions  last seen  existing skill",
            "1  デプロイ (weak)  1         -          x, y?", "", "? = only uses similar commands", "",
            "command  runs  sessions  last seen", "/ship    3     2         2026-12-01", "", "note: w"])

    def test_all_projects_scope(self):
        _, out = self.run_main("--root", self.root, "--cwd", "/nowhere", "--all")
        self.assertEqual(json.loads(out)["candidates"][0]["count"], 4)


class RealShapeTest(unittest.TestCase):
    """Shapes seen in real transcripts: long prompts with typos and extra instructions,
    and runs where exploration (cat, ls, Read) outnumbers the actual workflow steps."""

    def test_long_prompts_cluster_and_exploration_is_dropped(self):
        prompts = [
            "check this project and update outdated packages, run the tests, only commit under my own git user",
            "chexck outdated packages and update them, run tests then commit under my git user only",
            "update the outdated packages in this project and run the tests, commit with my git user",
        ]
        tools = ["Bash:cat", "Read", "Bash:npm outdated", "Bash:ls", "Bash:whence", "Bash:npm install",
                 "Read", "Bash:npm test", "Bash:git commit"]
        turns = [{"session": "s%d" % i, "prompt": p, "ts": NOW, "cwd": CWD, "tools": list(tools),
                  "commands": [], "files": []} for i, p in enumerate(prompts)]
        cands = ms.mine(turns, now=NOW)
        self.assertEqual(cands[0]["count"], 3)
        self.assertEqual(cands[0]["typical_tool_sequence"],
                         ["Bash:npm outdated", "Bash:npm install", "Bash:npm test", "Bash:git commit"])


class SmallRunsTest(unittest.TestCase):
    """End-to-end runs on a few hand-written lines."""

    def mine(self, sessions, *argv):
        with tempfile.TemporaryDirectory() as root:
            proj = os.path.join(root, ms.encode_cwd(CWD))
            os.makedirs(proj)
            for name, lines in sessions.items():
                with open(os.path.join(proj, name + ".jsonl"), "w") as fh:
                    fh.write("\n".join(json.dumps(x) for x in lines))
            code, out = MinerTest.run_main("--root", root, "--cwd", CWD, *argv)
            self.assertEqual(code, 0)
            return json.loads(out), out

    def test_finds_project_from_subfolder_or_name(self):
        line = human("deploy shop staging smoke", ts(1))
        path = "/work/shop_app"
        with tempfile.TemporaryDirectory() as root:
            proj = os.path.join(root, ms.encode_cwd(path))
            os.makedirs(proj)
            with open(os.path.join(proj, "a.jsonl"), "w") as fh:
                fh.write(json.dumps(line))
            for args in (["--cwd", path + "/src/ui"], ["--cwd", path + "/"], ["--project", "shop_app"],
                         ["--project", "shop app"], ["--project", path + "/"],
                         ["--cwd", path + "/src", "--session", "latest"]):
                code, out = MinerTest.run_main("--root", root, *args)
                self.assertEqual((code, json.loads(out)["prompts_scanned"]), (0, 1), args)
            self.assertEqual(MinerTest.run_main("--root", root, "--cwd", "/work/other")[0], 2)

    def test_home_sessions_are_not_a_subfolders_project(self):
        with tempfile.TemporaryDirectory() as root, mock.patch.dict(os.environ, HOME="/home/me"):
            os.makedirs(os.path.join(root, "-home-me"))
            with open(os.path.join(root, "-home-me", "a.jsonl"), "w") as fh:
                fh.write(json.dumps(human("deploy shop staging", ts(1))))
            self.assertEqual(MinerTest.run_main("--root", root, "--cwd", "/home/me/new")[0], 2)
            self.assertEqual(MinerTest.run_main("--root", root, "--cwd", "/home/me")[0], 0)

    def test_config_dir_variable(self):
        with tempfile.TemporaryDirectory() as cfg, mock.patch.dict(os.environ, CLAUDE_CONFIG_DIR=cfg):
            proj = os.path.join(cfg, "projects", ms.encode_cwd(CWD))
            os.makedirs(proj)
            with open(os.path.join(proj, "a.jsonl"), "w") as fh:
                fh.write(json.dumps(human("deploy shop staging", ts(1))))
            self.assertEqual(MinerTest.run_main("--cwd", CWD)[0], 0)

    def test_slash_commands_counted(self):
        text = "<command-message>ship</command-message>\n<command-name>/ship</command-name>\n<command-args>shop staging</command-args>"
        line = human(text, ts(1))
        line["message"]["content"] = text  # real command lines are plain strings
        builtin = {k: v for k, v in line.items() if k not in ("origin", "promptSource")}
        builtin = dict(builtin, message={"content": text.replace("ship<", "compact<")})
        rep, _ = self.mine({"a": [line, builtin], "b": [line], "c": [line, builtin, builtin]})
        self.assertEqual([(c["command"], c["count"], c["sessions"]) for c in rep["slash_commands"]], [("/ship", 3, 3)])
        self.assertEqual((rep["prompts_scanned"], rep["candidates"]), (0, []))
        self.assertFalse(any("format may have changed" in w for w in rep["warnings"]))

    def existing(self, tmp, sessions, *argv):
        """Write {project path: [session names]} transcripts, mine, return existing_skills per candidate."""
        for cwd, names in sessions.items():
            proj = os.path.join(tmp, "cfg", "projects", ms.encode_cwd(cwd))
            os.makedirs(proj)
            for n in names:
                with open(os.path.join(proj, n + ".jsonl"), "w") as fh:
                    fh.write(json.dumps(dict(human("deploy the shop app to staging", ts(1)), cwd=cwd)))
        code, out = MinerTest.run_main("--root", os.path.join(tmp, "cfg", "projects"), *argv)
        self.assertEqual(code, 0)
        self.assertNotIn("_cwds", out)
        self.assertTrue(all(s["match"] == "words" for c in json.loads(out)["candidates"] for s in c["existing_skills"]))
        return [[(s["name"], s["where"], os.path.relpath(s["path"], tmp)) for s in c["existing_skills"]]
                for c in json.loads(out)["candidates"]]

    @staticmethod
    def add_skill(tmp, folder, name, desc="Ships it."):
        d = os.path.join(tmp, folder, name)
        os.makedirs(d)
        with open(os.path.join(d, "SKILL.md"), "w") as fh:
            fh.write("---\nname: %s\ndescription: %s\n---\n" % (name, desc))
        return os.path.join(folder, name, "SKILL.md")

    def test_existing_skills_personal_project_and_plugin(self):
        with tempfile.TemporaryDirectory() as tmp:
            shop = os.path.join(tmp, "shop")
            personal = self.add_skill(tmp, "cfg/skills", "deploy-staging")
            by_phrase = self.add_skill(tmp, "cfg/skills", "shipper", 'Use for "deploy the shop".')
            self.add_skill(tmp, "cfg/skills", "write-blog")
            old = self.add_skill(tmp, "cfg/plugins/cache/market/ops/1.0.0/skills", "deploy-app")
            os.utime(os.path.join(tmp, old), (1, 1))
            plugin = self.add_skill(tmp, "cfg/plugins/cache/market/ops/1.1.0/skills", "deploy-app")
            local = self.add_skill(tmp, "shop/.claude/skills", "deploy-staging")  # same name as the personal one
            # sessions ran in a subfolder: the skill in the project root still counts
            got = self.existing(tmp, {os.path.join(shop, "src", "ui"): "abc"}, "--cwd", os.path.join(shop, "src", "ui"))
            self.assertEqual(got, [[("deploy-app", "plugin", plugin), ("deploy-staging", "personal", personal),
                                    ("deploy-staging", "project", local), ("shipper", "personal", by_phrase)]])

    def test_existing_skill_from_synced_plugin(self):
        with tempfile.TemporaryDirectory() as tmp:
            old = self.add_skill(tmp, "cfg/plugins/synced/me/ops/skills", "deploy-app")
            os.utime(os.path.join(tmp, old), (1, 1))
            new = self.add_skill(tmp, "cfg/plugins/synced/me/ops~g2/skills", "deploy-app")
            other = self.add_skill(tmp, "cfg/plugins/synced/me/web/skills", "deploy-shop")
            got = self.existing(tmp, {os.path.join(tmp, "shop"): "abc"}, "--cwd", os.path.join(tmp, "shop"))
            self.assertEqual(got, [[("deploy-app", "plugin", new), ("deploy-shop", "plugin", other)]])

    def test_project_skill_of_another_project_does_not_match(self):
        with tempfile.TemporaryDirectory() as tmp:
            a, b, c = (os.path.join(tmp, x) for x in ("a", "b", "c"))
            local = self.add_skill(tmp, "b/.claude/skills", "deploy-staging")
            os.makedirs(os.path.join(tmp, "cfg", "projects", ms.encode_cwd(b)))
            with open(os.path.join(tmp, "cfg", "projects", ms.encode_cwd(b), "z.jsonl"), "w") as fh:
                fh.write(json.dumps(dict(human("explain webhook retries", ts(1)), cwd=b)))
            self.assertEqual(self.existing(tmp, {a: "abc"}, "--all"), [[]])  # b was scanned, workflow is a's
            self.assertEqual(self.existing(tmp, {c: "de", os.path.join(b, "src"): "f"}, "--all"),
                             [[("deploy-staging", "project", local)]])  # workflow now also seen in b

    def test_existing_skill_matched_by_commands(self):
        def skill(tmp, name, body):
            with open(os.path.join(tmp, self.add_skill(tmp, "skills", name)), "a") as fh:
                fh.write(body)

        def match(skills, *steps, prompt="ship version nine"):
            cand = {"example_prompts": [prompt], "typical_tool_sequence": ["Edit"] + ["Bash:" + s for s in steps]}
            return [(s["name"], s["match"]) for s in ms.matching_skills(cand, set(), skills)]

        with tempfile.TemporaryDirectory() as tmp:
            skill(tmp, "a-release", "Run `git tag v1`, then `git push` and\n```\nnpm publish\ngofmt -l .\n```\n")
            skill(tmp, "b-git", "Use git commit, git push and curl. Try to make sure gofmt is nice.\n")
            skills = ms.installed_skills(tmp, set())
            self.assertEqual(match(skills, "git tag", "git push", "npm publish"), [("a-release", "commands")])
            self.assertEqual(match(skills, "git commit", "git push", "curl"), [])       # only shared commands
            self.assertEqual(match(skills, "git tag", "npm test", "git switch"), [])    # one step in common
            self.assertEqual(match(skills, "git tag", "git push", "terraform plan", "helm upgrade"), [])  # only half
            self.assertEqual(match(skills, "gofmt", "git push"), [("a-release", "commands")])  # prose word in b-git
            self.assertEqual(match(skills, "git tag", "npm publish", prompt="do b git now, a release"),
                             [("a-release", "commands")])  # name words too short to match on
            skill(tmp, "ship-version", "")
            self.assertEqual(match(ms.installed_skills(tmp, set()), "git tag", "npm publish"),
                             [("ship-version", "words"), ("a-release", "commands")])

    def test_malformed_lines_do_not_crash(self):
        rep, _ = self.mine({"a": [
            human("deploy shop staging", ts(1)),
            {"type": "assistant", "message": "text"}, {"type": "user", "message": "text"},
            tool("Bash", ts(1), command=["ls"]), tool(["x"], ts(1)), tool("Read", ts(1), file_path=3)]})
        self.assertEqual(rep["prompts_scanned"], 1)

    def test_secret_not_in_title_or_sequence(self):
        secret = FAKE_WORDS
        lines = [human("deploy staging password: " + secret, ts(1)),
                 tool("Bash", ts(1), command='PASSWORD="my %s" ./deploy.sh' % secret)]
        rep, out = self.mine({"a": lines, "b": lines, "c": lines})
        self.assertEqual(len(rep["candidates"]), 1)
        self.assertNotIn(secret, out)

    def test_forked_copy_is_not_a_repeat(self):
        line = dict(human("deploy shop staging smoke", ts(1)), uuid="u1")
        rep, _ = self.mine({"a": [line], "b": [line], "c": [line]})
        self.assertEqual((rep["prompts_scanned"], rep["candidates"]), (1, []))

    def test_no_space_script_clusters_with_readable_title(self):
        line = human("プロジェクトをデプロイ", ts(1))
        rep, _ = self.mine({"a": [line], "b": [line], "c": [line]})
        self.assertEqual(rep["candidates"][0]["title_guess"], "プロジェクトをデプロイ")

    def test_everyday_loop_ranks_below_workflow(self):
        def turn(s, prompt, tools):
            return {"session": s, "prompt": prompt, "ts": NOW, "cwd": CWD, "tools": tools, "commands": [], "files": []}
        words = ["alpha beta", "gamma delta", "omega sigma", "kappa lambda", "zeta theta", "iota rho"]
        turns = [turn("l%d" % (i % 2), words[i], ["Write", "Edit", "Bash:python3"] * 3) for i in range(3)]
        turns += [turn("w%d" % i, words[i + 3], ["Bash:npm version", "Bash:git tag", "Bash:npm publish"]) for i in range(3)]
        cands = ms.mine(turns, now=NOW)
        self.assertEqual(cands[0]["typical_tool_sequence"], ["Bash:npm version", "Bash:git tag", "Bash:npm publish"])
        self.assertEqual([c["generic"] for c in cands], [False] + [True] * (len(cands) - 1))
        self.assertGreater(len(cands), 1)


class HelpersTest(unittest.TestCase):
    def test_bash_heads(self):
        cases = {
            "cd app && pnpm test": ["pnpm test"],
            "S=/tmp/x; cat $S/out": ["cat"],
            "BUILD_ID=$(date +%s) gh pr create --fill": ["gh pr"],
            "git -C repo commit -m 'x'": ["git commit"],
            "pnpm --filter web build": ["pnpm build"],
            "for f in a b; do npm publish; done": ["npm publish"],
            "python3 -m pytest -q": ["python3 pytest"],
            "timeout 60 ./run.sh": ["run.sh"],
            "cd /x": [],
            # every chained command counts, and scripts are told apart
            "npm run build && ./deploy.sh staging && ./smoke.sh": ["npm run build", "deploy.sh", "smoke.sh"],
            "npm run test": ["npm run test"],
            "docker compose -f x.yml up -d": ["docker compose up"],
            "cat a.yml | kubectl apply -f - 2>&1 | tail -5": ["kubectl apply"],
            "(cd x && npm test)": ["npm test"],
            # quotes, comments and heredocs are not commands
            'PASSWORD="my %s" ./x.sh' % FAKE_PASSWORD: ["x.sh"],
            'echo "a; rm b"': [],
            "# don't stop\nnpm test # it's fine\ngit push": ["npm test", "git push"],
            'git commit -m "$(cat <<\'EOF\'\nit\'s; rm x (y)\nEOF\n)" && git push': ["git commit", "git push"],
            "python3 - <<'E'\nimport os; x\nE\nnpm test": ["python3", "npm test"],
            '"./my deploy.sh" now; git \\\n  push': ["git push"],
        }
        for cmd, want in cases.items():
            self.assertEqual(ms.bash_heads(cmd), want, cmd)

    def test_normalize_other_languages(self):
        self.assertIn("übersetze", ms.normalize("Übersetze den Brief"))
        self.assertEqual(ms.normalize("پروژه را مستقر کن"), ["پروژه", "را", "مستقر", "کن"])
        self.assertEqual(ms.normalize("デプロイ"), ["デプ", "プロ", "ロイ"])

    def test_long_unbroken_text_is_fast(self):
        start = time.perf_counter()
        ms.normalize("a" * 50000)
        redact("a-" * 25000)
        self.assertLess(time.perf_counter() - start, 5)  # was over a minute

    def test_redact_more_formats(self):
        v = "Zq9x" * 9
        for text in ("glpat-" + v, "npm_" + v, "hf_" + v, "xapp-1-" + v, "https://" + v + "@github.com/x",
                     "deploy --password " + v, "curl -s -u bob:" + v + " x", "redis://:" + v + "@h",
                     'PASSWORD="two ' + v + '"', '{\\"api_key\\":\\"' + v + '\\"}'):
            self.assertNotIn(v, redact(text), text[:20])
            self.assertTrue(find_secrets(text), text[:20])
        self.assertEqual(redact("password: " + FAKE_SHORT), "password: [REDACTED]")

    def test_placeholders_are_not_secrets(self):
        for text in ("API_KEY=YOUR_API_KEY", "`API_KEY=your-key-here`", "TOKEN=$GITHUB_TOKEN", 'TOKEN="${X}"',
                     "token: required", "max_tokens: 100000", "Authorization: Bearer YOUR_API_KEY_HERE",
                     "pass --token when needed", "--api-key 21st_sk_…`", "--api-key sk_12ab...", "{'tokens': total_used}", "api_key: {{ my_key }}", "api_key={{my_key}}", "docker run -u 1000:1000 x"):
            self.assertEqual(find_secrets(text), [], text)

    def test_strip_cd(self):
        self.assertEqual(ms.strip_cd("cd /x && S=/tmp/pad; npm test"), "npm test")
        self.assertEqual(ms.strip_cd("FOO=1 npm test"), "FOO=1 npm test")  # inline env stays

    def test_normalize_strips_paths_numbers_urls(self):
        words = ms.normalize("Deploy v1.2.3 of /srv/app to https://x.io and 'quoted thing' commit abc1234f")
        self.assertEqual(words, ["deploy", "commit"])

    def test_redact(self):
        self.assertEqual(redact("export OPENAI_API_KEY=" + FAKE_OPENAI), "export OPENAI_API_KEY=[REDACTED]")
        self.assertEqual(redact("password: " + FAKE_PASSWORD), "password: [REDACTED]")
        self.assertIn("[REDACTED]", redact("Authorization: Bea" + "rer " + FAKE_BEARER))
        self.assertEqual(redact("postgres://user:" + FAKE_PASSWORD + "@db/x"), "postgres://user:[REDACTED]@db/x")
        self.assertEqual(redact("SESSION_TOKEN=$(uuidgen) ./run.sh"), "SESSION_TOKEN=$(uuidgen) ./run.sh")
        self.assertEqual(find_secrets("nothing to see here, token budget is fine"), [])
        self.assertEqual(find_secrets(FAKE_AWS), ["aws-access-key"])
        # masked values and code are not secrets (else lint fails every redacted draft)
        self.assertEqual(find_secrets("API_KEY=[REDACTED] ./x  postgres://u:[REDACTED]@db"), [])
        self.assertEqual(find_secrets("secrets = find_secrets(text); token = get_token()"), [])


if __name__ == "__main__":
    unittest.main()
