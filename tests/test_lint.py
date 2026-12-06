"""ROUTER A8: lint passes on the pilots and each rule has a failing fixture."""
import json
import os
import re
import shutil
import tempfile
import unittest

from _support import LINT, SKILLS, run_cli

MIG = "techne-safe-migration"


def edit(path, fn):
    with open(path, encoding="utf-8") as f:
        text = f.read()
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(fn(text))


def sub(pattern, repl, count=1):
    return lambda t: re.sub(pattern, repl, t, count=count, flags=re.M)


def edit_json(path, fn):
    with open(path, encoding="utf-8") as f:
        obj = json.load(f)
    fn(obj)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f)


def skill_md(root):
    return os.path.join(root, MIG, "SKILL.md")


def triggers(root):
    return os.path.join(root, MIG, "triggers.json")


# rule -> mutation applied to a fresh copy of skills/
CASES = {
    "frontmatter-missing": lambda d: edit(skill_md(d), lambda t: t[4:]),
    "frontmatter-syntax": lambda d: edit(skill_md(d), sub(r"^compatibility:", "  - stray\ncompatibility:")),
    "frontmatter-key": lambda d: edit(skill_md(d), sub(r"^compatibility:", "owner: me\ncompatibility:")),
    "name-missing": lambda d: edit(skill_md(d), sub(r"^name: .*\n", "")),
    "name-format": lambda d: edit(skill_md(d), sub(r"^name: .*$", "name: Techne_Safe")),
    "name-folder": lambda d: edit(skill_md(d), sub(r"^name: .*$", "name: techne-other")),
    "description-length": lambda d: edit(skill_md(d), sub(r"^description: .*$", "description: " + "x" * 1025)),
    "compatibility-length": lambda d: edit(skill_md(d), sub(r"^compatibility: .*$", "compatibility: " + "x" * 501)),
    "metadata-type": lambda d: edit(skill_md(d), sub(r'^  version: "0\.2\.0"$', "  version: 0.2")),
    "metadata-triggers": lambda d: edit(skill_md(d), sub(r'^  triggers: .*$', '  triggers: "rules.json"')),
    "body-length": lambda d: edit(skill_md(d), lambda t: t + "line\n" * 150),
    "link-missing": lambda d: edit(skill_md(d), lambda t: t + "\nSee [x](references/nope.md).\n"),
    "skill-missing": lambda d: os.remove(skill_md(d)),
    "triggers-missing": lambda d: os.remove(triggers(d)),
    "triggers-json": lambda d: edit(triggers(d), lambda t: t + "}"),
    "triggers-key": lambda d: edit_json(triggers(d), lambda o: o.update(weight=5)),
    "triggers-schema": lambda d: edit_json(triggers(d), lambda o: o.update(schema="techne.triggers/2")),
    "triggers-skill": lambda d: edit_json(triggers(d), lambda o: o.update(skill="other")),
    "triggers-type": lambda d: edit_json(triggers(d), lambda o: o["rules"][0].update(lines="x")),
    "triggers-id": lambda d: edit_json(triggers(d), lambda o: o["rules"][1].update(id=o["rules"][0]["id"])),
    "triggers-glob": lambda d: edit_json(triggers(d), lambda o: o["rules"][0].update(paths=["a**b"])),
    "triggers-regex": lambda d: edit_json(triggers(d), lambda o: o["rules"][0].update(lines=["(unclosed"])),
    "order-missing": lambda d: os.remove(os.path.join(d, "ORDER")),
    "order-duplicate": lambda d: edit(os.path.join(d, "ORDER"), lambda t: t + MIG + "\n"),
    "order-unknown": lambda d: edit(os.path.join(d, "ORDER"), lambda t: t + "techne-ghost\n"),
    "order-missing-skill": lambda d: edit(os.path.join(d, "ORDER"), lambda t: t.replace(MIG + "\n", "")),
}


class Lint(unittest.TestCase):
    def test_pilots_are_clean(self):
        self.assertEqual(run_cli(LINT, SKILLS), (0, "", ""))

    def test_usage(self):
        self.assertEqual(run_cli(LINT)[0], 2)
        self.assertEqual(run_cli(LINT, os.path.join(SKILLS, "missing"))[0], 2)

    def test_each_rule_has_a_failing_fixture(self):
        for rule, mutate in CASES.items():
            with self.subTest(rule=rule):
                tmp = tempfile.mkdtemp()
                try:
                    d = os.path.join(tmp, "skills")
                    shutil.copytree(SKILLS, d)
                    mutate(d)
                    code, out, _ = run_cli(LINT, d)
                    self.assertEqual(code, 1, out)
                    self.assertIn(f": {rule}: ", out)
                    lines = out.splitlines()
                    self.assertEqual(lines, sorted(lines))
                finally:
                    shutil.rmtree(tmp)


if __name__ == "__main__":
    unittest.main()
