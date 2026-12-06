#!/usr/bin/env python3
"""TECHNE pilot trigger: deterministic, read-only skill selection over a git diff.

Spec: docs/design/ROUTER.md Part A (A1-A7). Python >= 3.10, standard library only.

    techne_trigger.py state --repo PATH --base REV
    techne_trigger.py route --rules DIR (--state FILE | --repo PATH --base REV)

Selecting a skill only says "load and read it". It never authorizes an action.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys

STATE_SCHEMA = "techne.state/1"
TRIGGERS_SCHEMA = "techne.triggers/1"
RESULT_SCHEMA = "techne.trigger-result/1"
LINE_CAP, PATH_LINE_CAP, TOTAL_LINE_CAP, BINARY_SNIFF = 2000, 5000, 50000, 8000
MAX_SKILLS = 3

# Pinned so user git config cannot change paths or which lines count as added (ROUTER A4).
GIT_CFG = ["-c", "core.quotepath=off", "-c", "core.autocrlf=false", "-c", "core.safecrlf=false",
           "-c", "core.excludesFile=", "-c", "diff.relative=false"]
DIFF_FLAGS = ["--no-color", "--no-renames", "--no-ext-diff", "--no-textconv", "--no-relative",
              "--diff-algorithm=myers", "--ignore-submodules=all"]

RULE_ID = re.compile(r"^[A-Z][0-9]+$")
TOP_KEYS = {"schema", "skill", "exclude_if_only", "rules"}
RULE_KEYS = {"id", "why", "paths", "paths_not", "lines"}


class Fail(Exception):
    def __init__(self, exit_code: int, code: str, message: str):
        super().__init__(message)
        self.exit_code, self.code, self.message = exit_code, code, message


def dump(obj) -> str:
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":")) + "\n"


# ---------------------------------------------------------------- glob (A5)

class GlobError(ValueError):
    pass


def _translate(s: str, top: bool) -> str:
    if top and s == "**":
        return ".+"
    out, i = [], 0
    while i < len(s):
        if top and i == 0 and s.startswith("**/"):
            out.append("(?:[^/]+/)*"); i += 3; continue
        if top and s.startswith("/**/", i):
            out.append("/(?:[^/]+/)*"); i += 4; continue
        if top and s.startswith("/**", i) and i + 3 == len(s):
            out.append("/.+"); i += 3; continue
        c = s[i]
        if s.startswith("**", i):
            raise GlobError("'**' only allowed as '**/' at start, '/**/' in middle, '/**' at end, or alone")
        if c in "[]":
            raise GlobError("character classes are not supported")
        if c == "}":
            raise GlobError("unmatched '}'")
        if c == "*":
            out.append("[^/]*")
        elif c == "?":
            out.append("[^/]")
        elif c == "\\":
            if i + 1 >= len(s):
                raise GlobError("trailing backslash")
            out.append(re.escape(s[i + 1])); i += 1
        elif c == "{":
            if not top:
                raise GlobError("nested braces are not supported")
            j = s.find("}", i)
            if j < 0:
                raise GlobError("unclosed '{'")
            inner = s[i + 1:j]
            if "{" in inner:
                raise GlobError("nested braces are not supported")
            out.append("(?:" + "|".join(_translate(a, False) for a in inner.split(",")) + ")")
            i = j
        else:
            out.append(re.escape(c))
        i += 1
    return "".join(out)


def compile_glob(pattern: str) -> re.Pattern:
    if not isinstance(pattern, str) or not pattern:
        raise GlobError("empty pattern")
    if pattern.startswith("/"):
        raise GlobError("patterns are repo-relative; no leading '/'")
    return re.compile(r"\A" + _translate(pattern, True) + r"\Z")


# ---------------------------------------------------------------- triggers (A6)

def validate_triggers(obj, folder: str | None = None) -> list[tuple[str, str]]:
    """Return (rule, message) problems; empty means valid. Shared by route and lint."""
    errs: list[tuple[str, str]] = []
    if not isinstance(obj, dict):
        return [("triggers-type", "top level must be an object")]
    for k in sorted(set(obj) - TOP_KEYS):
        errs.append(("triggers-key", f"unknown key '{k}'"))
    for k in sorted(TOP_KEYS - set(obj)):
        errs.append(("triggers-key", f"missing key '{k}'"))
    if obj.get("schema", TRIGGERS_SCHEMA) != TRIGGERS_SCHEMA:
        errs.append(("triggers-schema", f"schema must be '{TRIGGERS_SCHEMA}'"))
    skill = obj.get("skill")
    if "skill" in obj and not isinstance(skill, str):
        errs.append(("triggers-type", "'skill' must be a string"))
    elif folder is not None and "skill" in obj and skill != folder:
        errs.append(("triggers-skill", f"skill '{skill}' does not match folder '{folder}'"))
    errs += _check_globs(obj.get("exclude_if_only", []), "exclude_if_only")
    rules = obj.get("rules", [])
    if not isinstance(rules, list):
        return errs + [("triggers-type", "'rules' must be a list")]
    seen = set()
    for n, rule in enumerate(rules):
        where = f"rules[{n}]"
        if not isinstance(rule, dict):
            errs.append(("triggers-type", f"{where} must be an object")); continue
        for k in sorted(set(rule) - RULE_KEYS):
            errs.append(("triggers-key", f"{where}: unknown key '{k}'"))
        for k in sorted(RULE_KEYS - set(rule)):
            errs.append(("triggers-key", f"{where}: missing key '{k}'"))
        rid = rule.get("id")
        if "id" in rule and (not isinstance(rid, str) or not RULE_ID.match(rid)):
            errs.append(("triggers-id", f"{where}: id must match ^[A-Z][0-9]+$"))
        elif rid in seen:
            errs.append(("triggers-id", f"{where}: duplicate id '{rid}'"))
        seen.add(rid)
        if "why" in rule and (not isinstance(rule["why"], str) or not rule["why"].strip()):
            errs.append(("triggers-type", f"{where}: 'why' must be a non-empty string"))
        errs += _check_globs(rule.get("paths", []), f"{where}.paths")
        errs += _check_globs(rule.get("paths_not", []), f"{where}.paths_not")
        lines = rule.get("lines", [])
        if not isinstance(lines, list):
            errs.append(("triggers-type", f"{where}.lines must be a list")); continue
        for rx in lines:
            if not isinstance(rx, str) or not rx:
                errs.append(("triggers-type", f"{where}.lines entries must be non-empty strings")); continue
            try:
                re.compile(rx)
            except re.error as e:
                errs.append(("triggers-regex", f"{where}: {rx!r}: {e}"))
    return errs


def _check_globs(globs, where: str) -> list[tuple[str, str]]:
    if not isinstance(globs, list):
        return [("triggers-type", f"{where} must be a list")]
    errs = []
    for g in globs:
        try:
            compile_glob(g)
        except GlobError as e:
            errs.append(("triggers-glob", f"{where}: {g!r}: {e}"))
    return errs


def load_rules(rules_dir: str) -> list[dict]:
    """Load skills in ORDER; raise Fail(2, 'rules') on any problem."""
    try:
        with open(os.path.join(rules_dir, "ORDER"), encoding="utf-8") as f:
            order = [ln.strip() for ln in f if ln.strip()]
    except OSError as e:
        raise Fail(2, "rules", f"cannot read ORDER: {e.strerror}")
    if len(set(order)) != len(order):
        raise Fail(2, "rules", "ORDER lists a skill twice")
    skills = []
    for name in order:
        path = os.path.join(rules_dir, name, "triggers.json")
        try:
            with open(path, encoding="utf-8") as f:
                obj = json.load(f)
        except (OSError, ValueError) as e:
            raise Fail(2, "rules", f"{name}/triggers.json: {e}")
        errs = validate_triggers(obj, name)
        if errs:
            raise Fail(2, "rules", f"{name}/triggers.json: {errs[0][1]}")
        skills.append({
            "skill": name,
            "exclude": [compile_glob(g) for g in obj["exclude_if_only"]],
            "rules": [{"id": r["id"],
                       "paths": [compile_glob(g) for g in (r["paths"] or ["**"])],
                       "paths_not": [compile_glob(g) for g in r["paths_not"]],
                       "lines": [re.compile(x) for x in r["lines"]]} for r in obj["rules"]],
        })
    return skills


def _any(globs, path: str) -> bool:
    return any(g.fullmatch(path) for g in globs)


def route(skills: list[dict], state: dict) -> dict:
    paths, added = state["paths"], state["added"]
    selected, matched, excluded = [], {}, []
    for sk in skills:
        if paths and sk["exclude"] and all(_any(sk["exclude"], p) for p in paths):
            excluded.append(sk["skill"]); continue
        ids = sorted(r["id"] for r in sk["rules"] if any(
            _any(r["paths"], p) and not _any(r["paths_not"], p)
            and all(any(rx.search(ln) for ln in added.get(p, ())) for rx in r["lines"])
            for p in paths))
        if ids:
            selected.append(sk["skill"]); matched[sk["skill"]] = ids
    for s in selected[MAX_SKILLS:]:  # cannot bind with the 3-skill pilot; kept per ROUTER A1.5
        matched.pop(s)
    return {"base": state["base"], "excluded": sorted(excluded), "matched": matched,
            "paths_count": len(paths), "schema": RESULT_SCHEMA, "selected": selected[:MAX_SKILLS],
            "truncated": state["truncated"]}


# ---------------------------------------------------------------- state (A4)

def _git_env() -> dict:
    env = dict(os.environ)
    env.update({"GIT_OPTIONAL_LOCKS": "0", "GIT_NO_LAZY_FETCH": "1", "GIT_TERMINAL_PROMPT": "0",
                "GIT_PAGER": "cat", "LC_ALL": "C"})
    return env


def _arg(p: bytes):
    return p.decode("utf-8", "replace") if os.name == "nt" else p


def _git(cwd, args, code="git") -> bytes:
    try:
        r = subprocess.run(["git", *GIT_CFG, *args], cwd=cwd, env=_git_env(), stdin=subprocess.DEVNULL,
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    except FileNotFoundError:
        raise Fail(3, "git-missing", "git not found on PATH")
    except NotADirectoryError:
        raise Fail(3, "not-a-repo", "--repo is not a directory")
    if r.returncode != 0:
        msg = r.stderr.decode("utf-8", "replace").strip().splitlines()
        raise Fail(3, code, msg[-1] if msg else f"git {args[0]} failed")
    return r.stdout


def _lines(data: bytes) -> list[str]:
    parts = data.decode("utf-8", "replace").split("\n")
    if parts and parts[-1] == "":
        parts.pop()
    return [p[:-1] if p.endswith("\r") else p for p in parts]


def _added_from_diff(diff: bytes) -> list[str]:
    # Lines before the first hunk header are file headers; after it every '+' line is content,
    # so an added line beginning '++' is never mistaken for a '+++' header.
    out, in_hunk = [], False
    for ln in _lines(diff):
        if ln.startswith("@@"):
            in_hunk = True
        elif in_hunk and ln.startswith("+"):
            out.append(ln[1:])
    return out


def derive_state(repo: str, base: str) -> dict:
    if not os.path.isdir(repo):
        raise Fail(3, "not-a-repo", "--repo is not a directory")
    if _git(repo, ["rev-parse", "--is-inside-work-tree"], "not-a-repo").strip() != b"true":
        raise Fail(3, "not-a-repo", "not inside a git work tree")
    top = _git(repo, ["rev-parse", "--show-toplevel"], "not-a-repo").decode("utf-8", "replace").strip()
    base_sha = _git(top, ["rev-parse", "--verify", "--quiet", "--end-of-options", base + "^{commit}"],
                    "bad-base").decode("ascii", "replace").strip()
    tracked = [p for p in _git(top, ["diff", "-z", "--name-only", *DIFF_FLAGS, base_sha, "--"]).split(b"\0") if p]
    untracked = [p for p in _git(top, ["ls-files", "-z", "--others", "--exclude-standard"]).split(b"\0") if p]
    entries = {}
    for p in tracked:
        entries[p.decode("utf-8", "replace")] = ("tracked", p)
    for p in untracked:
        raw = p.rstrip(b"/")  # an untracked nested repo is listed as 'dir/'
        entries.setdefault(raw.decode("utf-8", "replace"), ("untracked", raw))
    paths = sorted(entries)
    added, total, truncated = {}, 0, False
    for name in paths:
        kind, raw = entries[name]
        if kind == "tracked":
            lines = _added_from_diff(_git(top, ["diff", "-U0", *DIFF_FLAGS, base_sha, "--",
                                                _arg(b":(literal)" + raw)]))
        else:
            lines = _read_untracked(top, raw)
        kept = []
        for ln in lines:
            if len(kept) >= PATH_LINE_CAP or total >= TOTAL_LINE_CAP:
                truncated = True
                break
            if len(ln) > LINE_CAP:
                ln, truncated = ln[:LINE_CAP], True
            kept.append(ln)
            total += 1
        if kept:
            added[name] = kept
    return {"added": added, "base": base_sha, "paths": paths, "schema": STATE_SCHEMA, "truncated": truncated}


def _read_untracked(top: str, raw: bytes) -> list[str]:
    full = os.path.join(top if os.name == "nt" else top.encode("utf-8"), _arg(raw))
    if os.path.islink(full):
        target = os.readlink(full)
        return [target.decode("utf-8", "replace") if isinstance(target, bytes) else target]
    if not os.path.isfile(full):
        return []
    with open(full, "rb") as f:
        data = f.read()
    if b"\0" in data[:BINARY_SNIFF]:
        return []
    return _lines(data)


def load_state(path: str) -> dict:
    try:
        with open(path, encoding="utf-8") as f:
            st = json.load(f)
    except (OSError, ValueError) as e:
        raise Fail(2, "state", f"cannot read state: {e}")
    ok = (isinstance(st, dict) and st.get("schema") == STATE_SCHEMA and isinstance(st.get("base"), str)
          and isinstance(st.get("truncated"), bool) and isinstance(st.get("paths"), list)
          and all(isinstance(p, str) for p in st["paths"]) and isinstance(st.get("added"), dict)
          and all(isinstance(k, str) and isinstance(v, list) and all(isinstance(x, str) for x in v)
                  for k, v in st["added"].items()))
    if not ok:
        raise Fail(2, "state", f"not a valid {STATE_SCHEMA} document")
    if set(st["added"]) - set(st["paths"]):
        raise Fail(2, "state", "'added' names a path missing from 'paths'")
    st["paths"] = sorted(set(st["paths"]))
    return st


# ---------------------------------------------------------------- CLI (A3)

class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Fail(2, "usage", message)


def main(argv=None) -> int:
    p = _Parser(prog="techne_trigger.py", description="Deterministic, read-only TECHNE skill trigger.")
    sub = p.add_subparsers(dest="cmd", required=True, parser_class=_Parser)
    s = sub.add_parser("state", help="print the techne.state/1 document for a repo")
    s.add_argument("--repo", required=True)
    s.add_argument("--base", required=True)
    r = sub.add_parser("route", help="print the techne.trigger-result/1 document")
    r.add_argument("--rules", required=True)
    r.add_argument("--state")
    r.add_argument("--repo")
    r.add_argument("--base")
    try:
        a = p.parse_args(argv)
        if a.cmd == "state":
            out = dump(derive_state(a.repo, a.base))
        else:
            if a.state is not None and (a.repo or a.base) or a.state is None and not (a.repo and a.base):
                raise Fail(2, "usage", "route needs --state FILE, or both --repo and --base")
            skills = load_rules(a.rules)
            st = load_state(a.state) if a.state is not None else derive_state(a.repo, a.base)
            out = dump(route(skills, st))
    except Fail as e:
        sys.stderr.write(f"techne-trigger: error: {e.code}: {e.message}\n")
        return e.exit_code
    sys.stdout.buffer.write(out.encode("utf-8"))
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
