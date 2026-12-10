import contextlib
import datetime as dt
import io
import json
import os
import sys
import tempfile
import unittest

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
        for step in ("Bash:npm run", "Bash:deploy.sh", "Bash:smoke.sh"):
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


class HelpersTest(unittest.TestCase):
    def test_bash_head(self):
        cases = {
            "cd app && pnpm test": "pnpm test",
            "S=/tmp/x; cat $S/out": "cat",
            "BUILD_ID=$(date +%s) gh pr create --fill": "gh pr",
            "git -C repo commit -m 'x'": "git commit",
            "pnpm --filter web build": "pnpm build",
            "for f in a b; do npm publish; done": "npm publish",
            "python3 -m pytest -q": "python3 pytest",
            "timeout 60 ./run.sh": "run.sh",
            "cd /x": None,
        }
        for cmd, want in cases.items():
            self.assertEqual(ms.bash_head(cmd), want, cmd)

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
