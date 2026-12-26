import contextlib
import io
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
from skill_recorder import lint_skill as ls  # noqa: E402

GOOD = '''---
name: deploy-staging
description: >
  Builds the shop app, deploys it to staging and runs the smoke test. Use when the user says
  "deploy to staging", "ship to staging", "run the smoke test", or "push a staging build".
---

# Deploy to staging

1. Run `npm run build`.
2. Run `./scripts/deploy.sh staging`.

## Examples

Input: deploy the shop app to staging
Output: build ok, deployed, smoke test 200

Input: ship to staging and check health
Output: deployed; /health returned 200

## Out of scope

Production deploys. Stop and ask if the build fails twice.

## Failure modes

- Smoke test 502: wait 30s and retry once, then report.
'''


def lint(text):
    return ls.lint(text)


def failed(text):
    return {f["rule"] for f in ls.lint(text)["failed"]}


class LintTest(unittest.TestCase):
    def test_good_skill_scores_100(self):
        res = lint(GOOD)
        self.assertEqual((res["score"], res["failed"], res["secrets"]), (100, [], False))

    def test_frontmatter_block_scalar_and_quotes(self):
        meta, _ = ls.parse(GOOD)
        self.assertTrue(meta["description"].startswith("Builds the shop app"))
        meta, _ = ls.parse('---\nname: "x-y"\ndescription: \'it\'\'s quoted\'\n---\n')
        self.assertEqual(meta, {"name": "x-y", "description": "it's quoted"})

    def test_missing_frontmatter_fails_dependent_rules(self):
        self.assertTrue({"frontmatter", "name", "description-length", "triggers", "what-and-when"} <= failed("# hi\n"))

    def test_each_rule_detects_its_defect(self):
        cases = {
            "name": GOOD.replace("name: deploy-staging", "name: Deploy_Staging"),
            "triggers": GOOD.replace('"run the smoke test", or "push a staging build"', "smoke tests"),
            "what-and-when": GOOD.replace("Use when the user says", "Triggers:"),
            "examples": GOOD.replace("Input: ship to staging and check health\n", ""),
            "failure-modes": GOOD.replace("- Smoke test 502: wait 30s and retry once, then report.\n", ""),
            "boundaries": GOOD.replace("## Out of scope", "## Notes"),
            "no-filler": GOOD.replace("Builds the shop app", "Helps with various deploy stuff for the shop app"),
            "length": GOOD + "line\n" * 200,
            "description-length": GOOD.replace("Builds the shop app, deploys it to staging and runs the smoke test. ", "x " * 200),
        }
        for rule, text in cases.items():
            self.assertIn(rule, failed(text), rule)

    def test_warns_between_150_and_200_lines(self):
        res = lint(GOOD + "line\n" * 140)
        self.assertEqual(res["score"], 100)
        self.assertEqual(len(res["warnings"]), 1)

    def test_secret_fails_even_with_high_score(self):
        text = GOOD.replace("./scripts/deploy.sh staging", "TOKEN=" + "ghp" + "_" + "x1Y2" * 9 + " ./deploy.sh")  # fake, split for scanners
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "SKILL.md"), "w") as fh:
                fh.write(text)
            with contextlib.redirect_stdout(io.StringIO()) as out:
                code = ls.main([d])
        self.assertEqual(code, 1)
        self.assertIn("95/100 FAIL", out.getvalue())

    def test_own_skill_passes(self):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            code = ls.main([os.path.join(HERE, "..", "plugin", "skills", "skill-recorder", "SKILL.md")])
        self.assertEqual(code, 0, out.getvalue())

    def test_title_and_code_comments_are_not_sections(self):
        base = GOOD.split("## Out of scope")[0]
        for text in (base.replace("# Deploy to staging", "# Fix deploy errors and scope"),
                     base + "\n```sh\n# out of scope\nls\n# errors\nls\n```\n"):
            self.assertEqual(failed(text), {"failure-modes", "boundaries"})

    def test_invalid_yaml_description(self):
        plain = "description: Builds the shop app"
        for bad in ("description: Deploys: builds the shop app", "description: Builds #1 shop app", "description: [x] the shop app"):
            text = GOOD.replace("description: >\n  Builds the shop app", bad)
            self.assertIn("frontmatter", failed(text), bad)
        self.assertNotIn("frontmatter", failed(GOOD.replace("description: >\n  Builds the shop app", plain)))

    def test_unfilled_template_text(self):
        for left in ("<describe the step>", "2. <...>", "Input: <real prompt from the sessions, sensitive parts replaced>"):
            res = lint(GOOD + "\n" + left + "\n")
            self.assertEqual((res["score"], [f["rule"] for f in res["failed"]]), (75, ["unfilled"]), left)
        for fine in ("Run `deploy <target env>`", "deploy to <target>", '<img src="a b">', "<br />", "```\nx <your id>\n```", "a < b and c > d"):
            self.assertEqual(failed(GOOD + "\n" + fine + "\n"), set(), fine)

    def test_placeholder_key_passes(self):
        self.assertEqual(failed(GOOD + "\nexport API_KEY=YOUR_API_KEY\n"), set())

    def test_bom_and_non_utf8_files(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "SKILL.md")
            for data, want in ((b"\xef\xbb\xbf" + GOOD.encode(), 0), (b"---\n\xff\xfe", 2)):
                with open(p, "wb") as fh:
                    fh.write(data)
                with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                    self.assertEqual(ls.main([p]), want)


if __name__ == "__main__":
    unittest.main()
