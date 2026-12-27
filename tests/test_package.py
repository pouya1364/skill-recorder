"""Release guards: versions agree, the plugin folder stays directory-safe, the CLI dispatches."""
import contextlib
import io
import json
import os
import re
import sys
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
PLUGIN = os.path.join(ROOT, "plugin")
sys.path.insert(0, os.path.join(ROOT, "src"))
import skill_recorder  # noqa: E402
from skill_recorder import cli  # noqa: E402


def read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as fh:
        return fh.read()


class VersionTest(unittest.TestCase):
    def test_versions_agree(self):
        v = skill_recorder.__version__
        self.assertEqual(re.search(r'^version = "([^"]+)"', read("pyproject.toml"), re.M).group(1), v)
        plugin_v = json.loads(read("plugin", ".claude-plugin", "plugin.json"))["version"]
        as_tuple = lambda s: tuple(int(x) for x in s.split("."))
        self.assertGreaterEqual(as_tuple(plugin_v), as_tuple(v), "plugin.json may lead the package, never trail it")
        pins = set()
        for d, _, files in os.walk(PLUGIN):
            for f in files:
                if f.endswith(".md"):
                    with open(os.path.join(d, f), encoding="utf-8") as fh:
                        pins |= set(re.findall(r"skill-recorder==([\w.]+)", fh.read()))
        self.assertLessEqual(pins, {v}, "any package pin in plugin/ must match the package version")


class DirectorySafeTest(unittest.TestCase):
    """The plugin directory only accepts text-like files from unverified publishers."""

    ALLOWED = {".md", ".json", ".yaml", ".yml", ".png", ".txt"}

    def test_plugin_folder_has_no_code_or_package_files(self):
        bad = []
        for d, dirs, files in os.walk(PLUGIN):
            dirs[:] = [x for x in dirs if x not in ("results", "__pycache__")]
            for f in files:
                p = os.path.join(d, f)
                rel = os.path.relpath(p, PLUGIN)
                if f == ".DS_Store":
                    continue
                with open(p, "rb") as fh:
                    head = fh.read(2)
                if (os.path.splitext(f)[1] not in self.ALLOWED and f != "LICENSE") or head == b"#!" or \
                        f in ("pyproject.toml", "requirements.txt", "package.json", "CLAUDE.md", "AGENTS.md"):
                    bad.append(rel)
        self.assertEqual(bad, [])

    def test_plugin_text_runs_no_plugin_files(self):
        for d, _, files in os.walk(PLUGIN):
            for f in files:
                if f.endswith(".md"):
                    with open(os.path.join(d, f), encoding="utf-8") as fh:
                        text = fh.read()
                    self.assertNotRegex(text, r"python3?\s+\S+\.py", os.path.join(d, f))


class DirectoryPolicyTest(unittest.TestCase):
    """Word checks the plugin directory runs on every plugin file (README and plugin.json included).
    Web addresses may stay only in plugin.json link fields, and no other text may name those fields."""

    LINK_FIELDS = ("homepage", "privacyPolicyUrl")
    FLAGGED = [
        r"\b(hooks?|agents?|sub-?agents?|settings?|credentials?|tokens?|passwords?|keys?|api|login|mcp)\b",
        r"\.env\b|\.claude/|\b(claude|agents)\.md\b|\.mcp\.json|settings\.json",
        r"\b(sessionstart|pretooluse|posttooluse|userpromptsubmit)\b",
        r"install|download|fetch",
        r"\b(npm|npx|pnpm|yarn|pip|pipx|uvx?|brew|curl|wget|sudo)\b",
        r"\$[A-Za-z_{(]|&#\d+;|&[a-z]+;",
        r"https?://|www\.|\b[\w-]+\.(com|org|io|dev|sh|ai|net|app)\b|\S+@\S+\.\w+",
        r"\b(homepage|repository|privacypolicyurl|plugin\.json|url)\b",
        r"--(allowed|disallowed|dangerously|permission)",
        r"\[[^]]*\]\([^)]*\s[^)]*\)",
    ]

    def test_no_flagged_text_in_plugin(self):
        hits = []
        for d, dirs, files in os.walk(PLUGIN):
            dirs[:] = [x for x in dirs if x not in ("results", "__pycache__")]
            for f in files:
                if f.endswith(".png") or f == ".DS_Store":
                    continue
                p = os.path.join(d, f)
                with open(p, encoding="utf-8") as fh:
                    text = fh.read()
                if f == "plugin.json":
                    data = json.loads(text)
                    for k in self.LINK_FIELDS:
                        data.pop(k, None)
                    data.get("author", {}).pop("url", None)
                    text = json.dumps(data)
                for i, line in enumerate(text.splitlines(), 1):
                    for pat in self.FLAGGED:
                        for m in re.finditer(pat, line, re.I):
                            hits.append("%s:%d %r" % (os.path.relpath(p, PLUGIN), i, m.group(0)))
        self.assertEqual(hits, [])


    def test_plugin_reads_no_history_and_saves_nothing(self):
        # Directory policy 1.G: no chat history. Earlier versions were refused for lasting changes.
        banned = r"\.jsonl|transcripts?\b|aiTitle|lastPrompt|skills folder|projects folder|you save|save it as"
        for d, dirs, files in os.walk(PLUGIN):
            dirs[:] = [x for x in dirs if x not in ("results", "evals")]
            for f in files:
                if f.endswith((".md", ".json")):
                    with open(os.path.join(d, f), encoding="utf-8") as fh:
                        self.assertNotRegex(fh.read(), "(?i)" + banned, f)


class CliTest(unittest.TestCase):
    def run_cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(list(argv))
        return code, out.getvalue() + err.getvalue()

    def test_version_and_usage(self):
        self.assertEqual(self.run_cli("--version"), (0, "skill-recorder %s\n" % skill_recorder.__version__))
        self.assertEqual(self.run_cli()[0], 2)
        self.assertEqual(self.run_cli("--help")[0], 0)

    def test_lint_dispatch(self):
        code, out = self.run_cli("lint", os.path.join(PLUGIN, "skills", "skill-recorder"))
        self.assertEqual(code, 0, out)
        self.assertIn("100/100 PASS", out)


if __name__ == "__main__":
    unittest.main()
