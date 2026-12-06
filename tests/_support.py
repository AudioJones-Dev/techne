"""Shared test helpers: paths, CLI runner, and throwaway git repos with isolated git config."""
from __future__ import annotations

import os
import shutil
import stat
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS = os.path.join(ROOT, "tools")
SKILLS = os.path.join(ROOT, "skills")
TRIGGER = os.path.join(TOOLS, "techne_trigger.py")
LINT = os.path.join(TOOLS, "lint.py")
FIXTURES = os.path.join(ROOT, "tests", "fixtures", "rules")
sys.path.insert(0, TOOLS)


def clean_env(global_config: str | None = None) -> dict:
    """Environment whose git sees no user/system config unless global_config is given."""
    env = dict(os.environ)
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    env["GIT_CONFIG_GLOBAL"] = global_config or os.devnull
    for k in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"):
        env.pop(k, None)
    return env


def run_cli(script: str, *args: str, env: dict | None = None, cwd: str | None = None):
    r = subprocess.run([sys.executable, "-I", script, *args], capture_output=True, env=env or clean_env(), cwd=cwd)
    return r.returncode, r.stdout.decode("utf-8"), r.stderr.decode("utf-8")


class Repo:
    """A throwaway git repo. Use as a context manager; it removes itself."""

    def __init__(self):
        self.path = tempfile.mkdtemp(prefix="techne-test-")
        self.env = clean_env()
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", "techne-test")
        self.git("config", "user.email", "techne-test@example.invalid")
        self.git("config", "commit.gpgsign", "false")

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        for d, dirs, files in os.walk(self.path):
            for n in dirs + files:
                try:
                    os.chmod(os.path.join(d, n), stat.S_IWRITE | stat.S_IREAD | stat.S_IEXEC)
                except OSError:
                    pass
        shutil.rmtree(self.path, ignore_errors=True)

    def git(self, *args: str) -> str:
        r = subprocess.run(["git", *args], cwd=self.path, env=self.env, capture_output=True)
        if r.returncode:
            raise RuntimeError(f"git {' '.join(args)}: {r.stderr.decode('utf-8', 'replace')}")
        return r.stdout.decode("utf-8", "replace").strip()

    def write(self, rel: str, data) -> None:
        full = os.path.join(self.path, *rel.split("/"))
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "wb") as f:
            f.write(data if isinstance(data, bytes) else data.encode("utf-8"))

    def commit(self, msg: str = "c") -> str:
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", msg)
        return self.git("rev-parse", "HEAD")
