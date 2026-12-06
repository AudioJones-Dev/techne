"""ROUTER A6/A7: rule fixtures, ORDER, cap, and --state input handling."""
import glob
import json
import os
import shutil
import tempfile
import unittest

from _support import FIXTURES, SKILLS, TRIGGER, run_cli
from techne_trigger import dump, load_rules, route


def fixtures():
    for path in sorted(glob.glob(os.path.join(FIXTURES, "*.json"))):
        with open(path, encoding="utf-8") as f:
            yield json.load(f)


class RuleFixtures(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.skills = load_rules(SKILLS)

    def test_fixture_counts(self):
        kinds = [fx["kind"] for fx in fixtures()]
        self.assertGreaterEqual(kinds.count("positive"), 15)
        self.assertGreaterEqual(kinds.count("negative"), 15)

    def test_every_fixture_routes_as_expected(self):
        for fx in fixtures():
            with self.subTest(fixture=fx["id"]):
                self.assertEqual(dump(route(self.skills, dict(fx["state"]))), dump(fx["expected"]))

    def test_cli_with_shuffled_state_is_byte_identical(self):
        tmp = tempfile.mkdtemp()
        try:
            for fx in fixtures():
                if len(fx["state"]["paths"]) < 2 and fx["id"] not in ("P1", "N1", "K1"):
                    continue
                st = dict(fx["state"], paths=list(reversed(fx["state"]["paths"])))
                p = os.path.join(tmp, fx["id"] + ".json")
                with open(p, "w", encoding="utf-8") as f:
                    json.dump(st, f)
                with self.subTest(fixture=fx["id"]):
                    code, out, err = run_cli(TRIGGER, "route", "--rules", SKILLS, "--state", p)
                    self.assertEqual((code, err), (0, ""))
                    self.assertEqual(out, dump(fx["expected"]))
        finally:
            shutil.rmtree(tmp)


class Selection(unittest.TestCase):
    def test_zero_paths_selects_nothing_and_excludes_nothing(self):
        st = {"added": {}, "base": "0" * 40, "paths": [], "schema": "techne.state/1", "truncated": False}
        res = route(load_rules(SKILLS), st)
        self.assertEqual((res["selected"], res["excluded"], res["matched"]), ([], [], {}))

    def test_cap_of_three(self):
        tmp = tempfile.mkdtemp()
        try:
            names = [f"s{i}" for i in range(4)]
            for n in names:
                os.makedirs(os.path.join(tmp, n))
                with open(os.path.join(tmp, n, "triggers.json"), "w", encoding="utf-8") as f:
                    json.dump({"schema": "techne.triggers/1", "skill": n, "exclude_if_only": [],
                               "rules": [{"id": "A1", "why": "any", "paths": [], "paths_not": [], "lines": []}]}, f)
            with open(os.path.join(tmp, "ORDER"), "w", encoding="utf-8") as f:
                f.write("\n".join(reversed(names)) + "\n")
            st = {"added": {}, "base": "0" * 40, "paths": ["x"], "schema": "techne.state/1", "truncated": False}
            res = route(load_rules(tmp), st)
            self.assertEqual(res["selected"], ["s3", "s2", "s1"])  # ORDER, then cap
            self.assertEqual(sorted(res["matched"]), ["s1", "s2", "s3"])
        finally:
            shutil.rmtree(tmp)

    def test_invalid_state_and_rules_exit_2(self):
        tmp = tempfile.mkdtemp()
        try:
            bad = os.path.join(tmp, "s.json")
            with open(bad, "w", encoding="utf-8") as f:
                json.dump({"schema": "techne.state/1", "paths": ["a"], "added": {"b": ["x"]},
                           "base": "0", "truncated": False}, f)
            code, out, err = run_cli(TRIGGER, "route", "--rules", SKILLS, "--state", bad)
            self.assertEqual((code, out), (2, ""))
            self.assertTrue(err.startswith("techne-trigger: error: state: "))
            code, out, err = run_cli(TRIGGER, "route", "--rules", tmp, "--state", bad)
            self.assertEqual((code, out), (2, ""))
            self.assertTrue(err.startswith("techne-trigger: error: rules: "))
            self.assertEqual(err.count("\n"), 1)
        finally:
            shutil.rmtree(tmp)


if __name__ == "__main__":
    unittest.main()
