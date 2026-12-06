#!/usr/bin/env python3
"""Lint a TECHNE skills directory (docs/design/ROUTER.md A8).

    lint.py DIR     exit 0 clean, 1 problems found (one per line, sorted), 2 usage error
"""
from __future__ import annotations

import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from techne_trigger import validate_triggers  # noqa: E402

NAME = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
FM_KEYS = {"name", "description", "license", "compatibility", "metadata", "allowed-tools"}
BODY_MAX = 150
LINK = re.compile(r"\]\(([^)\s]+)\)")
KEY_LINE = re.compile(r"^([a-z][a-z0-9-]*):(?: (.*))?$")
META_LINE = re.compile(r"^  ([a-z][a-z0-9-]*): (\"[^\"\\]*\"|'[^']*')$")


def parse_frontmatter(text: str):
    """Minimal parser for the fixed SKILL.md shape. Returns (fields, body_lines, errors)."""
    lines = text.replace("\r\n", "\n").split("\n")
    if not lines or lines[0] != "---":
        return {}, lines, [("frontmatter-missing", "SKILL.md must start with '---'")]
    try:
        end = lines.index("---", 1)
    except ValueError:
        return {}, lines, [("frontmatter-missing", "no closing '---'")]
    fm, body, errs, fields = lines[1:end], lines[end + 1:], [], {}
    i = 0
    while i < len(fm):
        ln = fm[i]
        m = KEY_LINE.match(ln)
        if "\t" in ln or not m:
            errs.append(("frontmatter-syntax", f"unsupported line {i + 2}: {ln[:60]!r}")); i += 1; continue
        key, val = m.group(1), (m.group(2) or "").strip()
        if key in fields:
            errs.append(("frontmatter-syntax", f"duplicate key '{key}'"))
        i += 1
        if key == "metadata" and val == "":
            meta = {}
            while i < len(fm) and fm[i].startswith("  "):
                mm = META_LINE.match(fm[i])
                if mm:
                    meta[mm.group(1)] = mm.group(2)[1:-1]
                else:
                    errs.append(("metadata-type", f"metadata values must be quoted strings: {fm[i].strip()[:60]!r}"))
                i += 1
            fields[key] = meta
        elif val in (">", ">-", "|", "|-"):
            block = []
            while i < len(fm) and (fm[i].startswith("  ") or fm[i] == ""):
                block.append(fm[i].strip()); i += 1
            fields[key] = (" " if val.startswith(">") else "\n").join(block).strip()
        elif val[:1] in "\"'":
            if len(val) < 2 or val[-1] != val[0] or (val[0] == '"' and "\\" in val):
                errs.append(("frontmatter-syntax", f"bad quoted value for '{key}'"))
            fields[key] = val[1:-1]
        else:
            fields[key] = val
    return fields, body, errs


def lint_skill(root: str, name: str) -> list[tuple[str, str, str]]:
    d = os.path.join(root, name)
    out = []

    def err(rel, rule, msg):
        out.append((f"{name}/{rel}", rule, msg))

    skill_md = os.path.join(d, "SKILL.md")
    if not os.path.isfile(skill_md):
        err("SKILL.md", "skill-missing", "SKILL.md not found")
    else:
        with open(skill_md, encoding="utf-8") as f:
            fields, body, errs = parse_frontmatter(f.read())
        for rule, msg in errs:
            err("SKILL.md", rule, msg)
        for k in sorted(set(fields) - FM_KEYS):
            err("SKILL.md", "frontmatter-key", f"unknown key '{k}'")
        nm = fields.get("name")
        if not isinstance(nm, str) or not nm:
            err("SKILL.md", "name-missing", "name is required")
        else:
            if not NAME.match(nm) or len(nm) > 64:
                err("SKILL.md", "name-format", "name must be lowercase-hyphen and at most 64 characters")
            if nm != name:
                err("SKILL.md", "name-folder", f"name '{nm}' does not match folder '{name}'")
        desc = fields.get("description")
        if not isinstance(desc, str) or not 1 <= len(desc) <= 1024:
            err("SKILL.md", "description-length", "description must be 1-1024 characters")
        if "compatibility" in fields and not (isinstance(fields["compatibility"], str)
                                              and 1 <= len(fields["compatibility"]) <= 500):
            err("SKILL.md", "compatibility-length", "compatibility must be 1-500 characters")
        meta = fields.get("metadata")
        if not isinstance(meta, dict):
            err("SKILL.md", "metadata-type", "metadata must be a map of quoted strings")
        elif meta.get("triggers") != "triggers.json":
            err("SKILL.md", "metadata-triggers", "metadata.triggers must be \"triggers.json\"")
        while body and body[-1] == "":
            body = body[:-1]
        if len(body) > BODY_MAX:
            err("SKILL.md", "body-length", f"body is {len(body)} lines; limit {BODY_MAX}")
        for target in LINK.findall("\n".join(body)):
            if "://" in target or target.startswith(("mailto:", "#")):
                continue
            rel = target.split("#", 1)[0]
            if rel and not os.path.exists(os.path.join(d, *rel.split("/"))):
                err("SKILL.md", "link-missing", f"link target not found: {rel}")
    tj = os.path.join(d, "triggers.json")
    if not os.path.isfile(tj):
        err("triggers.json", "triggers-missing", "triggers.json not found")
    else:
        try:
            with open(tj, encoding="utf-8") as f:
                obj = json.load(f)
        except ValueError as e:
            err("triggers.json", "triggers-json", str(e))
        else:
            for rule, msg in validate_triggers(obj, name):
                err("triggers.json", rule, msg)
    return out


def lint(root: str) -> list[str]:
    skills = sorted(n for n in os.listdir(root) if os.path.isdir(os.path.join(root, n)) and not n.startswith("."))
    problems = []
    for n in skills:
        problems += lint_skill(root, n)
    order_path = os.path.join(root, "ORDER")
    if not os.path.isfile(order_path):
        problems.append(("ORDER", "order-missing", "ORDER not found"))
    else:
        with open(order_path, encoding="utf-8") as f:
            order = [ln.strip() for ln in f if ln.strip()]
        for n in sorted(set(order)):
            if order.count(n) > 1:
                problems.append(("ORDER", "order-duplicate", f"'{n}' listed more than once"))
            if n not in skills:
                problems.append(("ORDER", "order-unknown", f"'{n}' has no folder"))
        for n in skills:
            if n not in order:
                problems.append(("ORDER", "order-missing-skill", f"'{n}' is not listed"))
    return sorted(f"{p}: {r}: {m}" for p, r, m in problems)


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1 or not os.path.isdir(argv[0]):
        sys.stderr.write("usage: lint.py SKILLS_DIR\n")
        return 2
    problems = lint(argv[0])
    for line in problems:
        print(line)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
