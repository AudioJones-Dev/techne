"""ROUTER A5: glob dialect truth table and lint errors."""
import unittest

import _support  # noqa: F401  (puts tools/ on sys.path)
from techne_trigger import GlobError, compile_glob

TRUTH = [
    ("**/migrations/**", "migrations/001.sql", True),
    ("**/migrations/**", "db/migrations/001.sql", True),
    ("**/migrations/**", "db/migrations", False),
    ("docs/**", "docs", False),
    ("docs/**", "docs/a/b.md", True),
    ("*.sql", "a/b.sql", False),
    ("**/*.sql", "b.sql", True),
    ("**/{alembic/versions,db/migrate}/**", "alembic/versions/x.py", True),
    ("**/{alembic/versions,db/migrate}/**", "svc/db/migrate/x.rb", True),
    ("**/*.{test,spec}.*", "src/a.test.ts", True),
    ("**/*.{test,spec}.*", "src/latest.ts", False),
    ("**/{test,tests}/**", "testimonials/a.ts", False),
    ("**/Migrations/**", "db/migrations/x.sql", False),
    ("**/*backfill*.sql", "scripts/run_backfill_2.sql", True),
    ("a\\{b\\}.txt", "a{b}.txt", True),
    ("**", "x/y", True),
]


class GlobTruthTable(unittest.TestCase):
    def test_truth_table(self):
        for pattern, path, expected in TRUTH:
            with self.subTest(pattern=pattern, path=path):
                self.assertEqual(bool(compile_glob(pattern).fullmatch(path)), expected)

    def test_extra_semantics(self):
        self.assertTrue(compile_glob("a/**/b").fullmatch("a/b"))          # middle ** = zero segments
        self.assertTrue(compile_glob("a/**/b").fullmatch("a/x/y/b"))
        self.assertFalse(compile_glob("a?c").fullmatch("a/c"))            # ? never matches /
        self.assertFalse(compile_glob("a.b").fullmatch("axb"))            # . is literal

    def test_lint_errors(self):
        for bad in ["a**b", "**x", "x**", "{a,{b}}", "[ab]", "a{b", "a}b", "", "/abs", "x\\"]:
            with self.subTest(pattern=bad):
                with self.assertRaises(GlobError):
                    compile_glob(bad)


if __name__ == "__main__":
    unittest.main()
