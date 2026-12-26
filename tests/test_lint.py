import contextlib
import io
import json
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

    def run_main(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = ls.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    @staticmethod
    def skill(root, name, text=GOOD):
        os.makedirs(os.path.join(root, name))
        path = os.path.join(root, name, "SKILL.md")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
        return path

    def test_folder_of_skills_and_clashes(self):
        with tempfile.TemporaryDirectory() as d:
            a = self.skill(d, "a")
            b = self.skill(d, "b", GOOD.replace('"ship to staging", "run the smoke test", or', '"Ship to staging!", "b one", "b two", or')
                           .replace('"deploy to staging"', '"b three"').replace('"push a staging build"', '"b four"'))
            code, out, _ = self.run_main(d)
            self.assertEqual((code, out.count("PASS"), out.count("CLASH")), (0, 2, 1), out)
            self.assertIn("2 of 2 skills pass", out)
            data = json.loads(self.run_main(d, a, "--json")[1])  # `a` given twice counts once
            self.assertEqual(data["clashes"], [{"phrase": "ship to staging", "paths": [a, b]}])
            self.assertEqual(len(data["skills"]), 2)
            self.assertEqual(json.loads(self.run_main(a, "--json")[1])["score"], 100)  # one skill: same shape as before
            self.assertEqual(json.loads(self.run_main(os.path.dirname(a), "--json")[1])["path"], a)
            self.skill(d, "c", "no frontmatter")
            self.assertEqual(self.run_main(d)[0], 1)
            code, out, err = self.run_main(a, os.path.join(d, "nope"))
            self.assertEqual((code, "PASS" in out, "cannot read" in err), (2, True, True))
            os.makedirs(os.path.join(d, "empty"))
            self.assertEqual(self.run_main(os.path.join(d, "empty"))[0], 2)

    def test_missing_files_are_warned(self):
        text = GOOD + """
See [a](references/a.md#part), [b](references/b%20c.md), `references/gone.md` and `<skill-dir>/scripts/run.sh`.
Fine: [web](https://x.io/a.md), [mail](mailto:a@b.c), [here](#steps), [t](references/<topic>.md), `[x](code.md)`.
```
[x](references/in-code.md)
```
"""
        with tempfile.TemporaryDirectory() as d:
            path = self.skill(d, "a", text)
            os.makedirs(os.path.join(d, "a", "references"))
            for name in ("a.md", "b c.md"):
                open(os.path.join(d, "a", "references", name), "w").close()
            code, out, _ = self.run_main(path, "--json")
            self.assertEqual((code, json.loads(out)["warnings"]), (0, ["missing file: references/gone.md", "missing file: scripts/run.sh"]))

    def test_near_identical_triggers_count_once(self):
        text = GOOD.replace('"ship to staging", "run the smoke test", or "push a staging build"', '"Deploy to staging!", "deploy to  staging", or "deploy, to staging"')
        self.assertEqual(failed(text), {"triggers"})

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
