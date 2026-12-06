"""ROUTER A3/A4/A9: state derivation on real git repos, determinism, read-only guard, CLI errors."""
import contextlib
import io
import json
import os
import socket
import stat
import tempfile
import unittest

import techne_trigger as tt
from _support import SKILLS, TRIGGER, Repo, clean_env, run_cli


def state_of(repo_path, base, env=None):
    code, out, err = run_cli(TRIGGER, "state", "--repo", repo_path, "--base", base, env=env)
    if code:
        raise AssertionError(f"exit {code}: {err}")
    return out


def build_rich_repo(r: Repo) -> str:
    r.write("a.txt", "one\n")
    r.write("del.txt", "gone\n")
    r.write("ren_old.txt", "moved line\n")
    r.write("crlf.txt", b"a\r\n")
    r.write("mod.py", "x = 1\n")
    base = r.commit("base")
    r.write("db/migrations/0001.sql", "ALTER TABLE t ADD c int;\n")
    r.write("bin.bin", b"\x00\x01\x02binary")
    r.commit("after base")                                   # committed change
    r.write("mod.py", "x = 1\ny = 2\n++ plus\n")              # unstaged; '++ plus' shows as '+++ plus'
    r.write("staged.txt", "s1\n")
    r.git("add", "staged.txt")                               # staged
    os.remove(os.path.join(r.path, "del.txt"))               # deleted
    r.git("mv", "ren_old.txt", "ren_new.txt")                # rename -> delete + add
    r.write("crlf.txt", b"a\r\nb\r\n")                       # CRLF stripped
    r.write("dir/ünï.txt", "héllo\n")                        # non-ASCII path, untracked
    r.write("newdir/sub/u.txt", "u1\nu2")                    # untracked in a new dir, no final newline
    r.write("ub.dat", b"\x00x")                              # untracked binary
    with open(os.path.join(r.path, ".git", "info", "exclude"), "a", encoding="utf-8") as f:
        f.write("*.log\n")
    r.write("x.log", "ignored\n")                            # excluded by repo-local rules
    return base


RICH_ADDED = {
    "crlf.txt": ["b"],
    "db/migrations/0001.sql": ["ALTER TABLE t ADD c int;"],
    "dir/ünï.txt": ["héllo"],
    "mod.py": ["y = 2", "++ plus"],
    "newdir/sub/u.txt": ["u1", "u2"],
    "ren_new.txt": ["moved line"],
    "staged.txt": ["s1"],
}
RICH_PATHS = sorted(["bin.bin", "crlf.txt", "db/migrations/0001.sql", "del.txt", "dir/ünï.txt", "mod.py",
                     "newdir/sub/u.txt", "ren_new.txt", "ren_old.txt", "staged.txt", "ub.dat"])

HOSTILE_CONFIG = """[core]
\tautocrlf = true
\tquotepath = true
\texcludesFile = {excludes}
[diff]
\talgorithm = patience
\tnoprefix = true
\trelative = true
\texternal = techne-nonexistent-diff-tool
\tmnemonicPrefix = true
[color]
\tui = always
[status]
\tshowUntrackedFiles = normal
"""


class StateDerivation(unittest.TestCase):
    def test_rich_repo_byte_for_byte(self):
        with Repo() as r:
            base = build_rich_repo(r)
            expected = tt.dump({"added": RICH_ADDED, "base": base, "paths": RICH_PATHS,
                                "schema": "techne.state/1", "truncated": False})
            self.assertEqual(state_of(r.path, base), expected)

    def test_determinism_under_hostile_user_config_and_subdir(self):
        with Repo() as r, tempfile.TemporaryDirectory() as tmp:
            base = build_rich_repo(r)
            clean = state_of(r.path, base)
            excludes = os.path.join(tmp, "excludes").replace("\\", "/")
            with open(excludes, "w", encoding="utf-8") as f:
                f.write("*.txt\n*.dat\n")
            cfg = os.path.join(tmp, "gitconfig")
            with open(cfg, "w", encoding="utf-8") as f:
                f.write(HOSTILE_CONFIG.format(excludes=excludes))
            hostile_env = clean_env(cfg)
            self.assertEqual(state_of(r.path, base, env=hostile_env), clean)
            self.assertEqual(state_of(os.path.join(r.path, "newdir"), base, env=hostile_env), clean)

    def test_caps_set_truncated(self):
        with Repo() as r:
            r.write("README", "r\n")
            base = r.commit()
            r.write("a.txt", "1234567\n2\n3\n4\n")
            r.write("b.txt", "x\ny\n")
            saved = (tt.LINE_CAP, tt.PATH_LINE_CAP, tt.TOTAL_LINE_CAP)
            tt.LINE_CAP, tt.PATH_LINE_CAP, tt.TOTAL_LINE_CAP = 5, 3, 4
            try:
                st = tt.derive_state(r.path, base)
            finally:
                tt.LINE_CAP, tt.PATH_LINE_CAP, tt.TOTAL_LINE_CAP = saved
            self.assertEqual(st["added"], {"a.txt": ["12345", "2", "3"], "b.txt": ["x"]})
            self.assertEqual(st["paths"], ["a.txt", "b.txt"])
            self.assertTrue(st["truncated"])

    def test_untracked_symlink_is_its_target_text(self):
        with Repo() as r:
            base = r.commit()
            try:
                os.symlink("target.txt", os.path.join(r.path, "link"))
            except (OSError, NotImplementedError) as e:
                self.skipTest(f"symlinks unavailable here: {e}")
            st = json.loads(state_of(r.path, base))
            self.assertEqual(st["added"].get("link"), ["target.txt"])

    def test_submodule_changes_are_ignored(self):
        with Repo() as inner, Repo() as outer:
            inner.write("f.txt", "f\n")
            inner.commit()
            outer.git("-c", "protocol.file.allow=always", "submodule", "add", "-q", inner.path, "sub")
            base = outer.commit()
            with open(os.path.join(outer.path, "sub", "f.txt"), "a", encoding="utf-8") as f:
                f.write("changed\n")
            with open(os.path.join(outer.path, "sub", "new.txt"), "w", encoding="utf-8") as f:
                f.write("n\n")
            st = json.loads(state_of(outer.path, base))
            self.assertEqual((st["paths"], st["added"]), ([], {}))


class CliErrors(unittest.TestCase):
    def assertFails(self, args, exit_code, code):
        rc, out, err = run_cli(TRIGGER, *args)
        self.assertEqual((rc, out), (exit_code, ""), err)
        self.assertTrue(err.startswith(f"techne-trigger: error: {code}: "), err)
        self.assertEqual(err.count("\n"), 1)

    def test_usage(self):
        self.assertFails(["state", "--repo", "."], 2, "usage")
        self.assertFails(["route", "--rules", SKILLS], 2, "usage")
        self.assertFails(["route", "--rules", SKILLS, "--state", "x", "--repo", "."], 2, "usage")
        self.assertFails(["bogus"], 2, "usage")

    def test_not_a_repo(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertFails(["state", "--repo", tmp, "--base", "HEAD"], 3, "not-a-repo")
            self.assertFails(["state", "--repo", os.path.join(tmp, "missing"), "--base", "HEAD"], 3, "not-a-repo")

    def test_bad_base_and_unborn_head(self):
        with Repo() as r:
            self.assertFails(["state", "--repo", r.path, "--base", "HEAD"], 3, "bad-base")
            r.commit()
            self.assertFails(["state", "--repo", r.path, "--base", "no-such-rev"], 3, "bad-base")


class RouteAndReadOnly(unittest.TestCase):
    def test_route_from_state_file_equals_route_from_repo(self):
        with Repo() as r, tempfile.TemporaryDirectory() as tmp:
            base = build_rich_repo(r)
            sf = os.path.join(tmp, "state.json")
            with open(sf, "w", encoding="utf-8") as f:
                f.write(state_of(r.path, base))
            a = run_cli(TRIGGER, "route", "--rules", SKILLS, "--repo", r.path, "--base", base)
            b = run_cli(TRIGGER, "route", "--rules", SKILLS, "--state", sf)
            self.assertEqual(a, b)
            self.assertEqual(json.loads(a[1])["selected"], ["techne-safe-migration"])

    def test_read_only_and_no_network(self):
        with Repo() as r:
            base = build_rich_repo(r)
            porcelain = r.git("status", "--porcelain", "--untracked-files=all")

            def snapshot():
                out = []
                for d, dirs, files in os.walk(r.path):
                    for n in sorted(dirs + files):
                        p = os.path.join(d, n)
                        s = os.lstat(p)
                        out.append((os.path.relpath(p, r.path), s.st_mtime_ns, s.st_size))
                return sorted(out)

            for d, dirs, files in os.walk(r.path):
                for n in files:
                    os.chmod(os.path.join(d, n), stat.S_IREAD)
            before = snapshot()

            def no_socket(*a, **k):
                raise AssertionError("network access attempted")

            buf = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
            real_socket, socket.socket = socket.socket, no_socket
            try:
                with contextlib.redirect_stdout(buf):
                    rc = tt.main(["route", "--rules", SKILLS, "--repo", r.path, "--base", base])
            finally:
                socket.socket = real_socket
            buf.flush()
            self.assertEqual(rc, 0)
            self.assertIn("techne-safe-migration", buf.buffer.getvalue().decode("utf-8"))
            cli = run_cli(TRIGGER, "route", "--rules", SKILLS, "--repo", r.path, "--base", base)
            self.assertEqual(cli[0], 0, cli[2])
            self.assertEqual(snapshot(), before)
            self.assertEqual(r.git("status", "--porcelain", "--untracked-files=all"), porcelain)


if __name__ == "__main__":
    unittest.main()
