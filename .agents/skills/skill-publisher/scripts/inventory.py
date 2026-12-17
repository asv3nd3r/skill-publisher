"""Read-only package inventory. No target imports, diffs, checkout or text filters."""
import ast
import hashlib
import os
import posixpath
import re
import subprocess
import sys
import unicodedata
from urllib.parse import unquote

RUNTIME = {"agents", "scripts", "references", "assets"}
NOTICES = re.compile(r"(?:LICEN[CS]E|COPYING|NOTICE)(?:[-.][\w.-]+)?", re.I)


def _imports(text):
    """Local Python modules, including 'from helpers import render'."""
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError, RecursionError):
        return
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names = [item.name for item in node.names]
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            names = [module] + [f"{module}.{item.name}" for item in node.names]
        else:
            continue
        for name in names:
            yield name.lstrip(".").replace(".", "/") + ".py"


def _paths(text, name):
    # Include commands in backticks, encoded Markdown paths, and quoted paths with spaces.
    paths = text.replace("\\", "/")
    for item in re.finditer(r"[\w./%-]+", paths):
        yield unquote(item.group().rstrip("."))
    for left, right in (('"', '"'), ("'", "'"), ("`", "`"), ("<", ">")):
        for item in re.finditer(left + r"([^" + right + r"\r\n]{1,512})" + right, paths):
            yield unquote(item.group(1))
    if name.endswith(".py"):
        yield from _imports(text)


def _unreferenced(payload):
    """Follow literal paths and imports from instructions and client metadata."""
    implicit = {"__init__.py", "requirements.txt", "pyproject.toml", "package.json",
                "package-lock.json", "go.mod", "Cargo.toml"}
    leaves = {posixpath.basename(p) for p in payload}
    todo = {p for p in payload if p in {"SKILL.md", "agents/openai.yaml"} or posixpath.basename(p) in implicit}
    visited = set()
    while todo:
        name = todo.pop()
        visited.add(name)
        data = payload[name]
        if b"\0" in data:
            continue
        text = data.decode("utf-8", "replace")
        here = posixpath.dirname(name)
        for target in _paths(text, name):
            if posixpath.basename(target) not in leaves:
                continue
            for root in ("", here):
                path = posixpath.normpath(posixpath.join(root, target))
                if path in payload and path not in visited:
                    todo.add(path)
    return sorted(p for p in payload if p.startswith(("agents/", "scripts/", "assets/", "references/"))
                  and p not in visited)


def _blob_id(data, head):
    oid = hashlib.new("sha256" if len(head) == 64 else "sha1")
    oid.update(f"blob {len(data)}\0".encode())
    oid.update(data)
    return oid.hexdigest()


def _in_package(name, prefix):
    if NOTICES.fullmatch(name):
        return True
    if not name.startswith(prefix):
        return False
    relative = name[len(prefix):]
    return relative == "SKILL.md" or NOTICES.fullmatch(relative) or (
        "/" in relative and (relative.partition("/")[0] in RUNTIME or (prefix and relative.startswith("evals/"))))


def _git(repo, base, payload):
    result = dict(git_status="no repository", head=None, untracked=[], ignored=[], added=[],
                  changed=[], deleted=[], line_endings=[])
    if not (repo / ".git").exists():
        return result
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_OPTIONAL_LOCKS="0", GIT_TERMINAL_PROMPT="0", GIT_NO_LAZY_FETCH="1", GIT_ALLOW_PROTOCOL="")

    def git(*args, data=b"", optional=False):
        command = ["git", "--no-replace-objects", "-C", str(repo), "-c", "core.fsmonitor=false", *args]
        run = subprocess.run(command, input=data, capture_output=True, env=env, timeout=15)
        if run.returncode != 0 and not (optional and run.returncode == 1):
            raise ValueError("Git inventory unavailable")
        return run.stdout

    # Include both copies of duplicate root notices. Other package names are skill-relative.
    notices = [p for p in payload if NOTICES.fullmatch(p) and (repo / p).is_file()]
    files = {str(base / p): data for p, data in payload.items() if (repo / base / p).is_file()}
    files.update({p: payload[p] for p in notices})
    prefix = "" if str(base) == "." else str(base) + "/"
    paths = [str(base)] if prefix else ["SKILL.md", *sorted(RUNTIME)]
    # Git can return precomposed Unicode for a decomposed filesystem path on macOS.
    spelling = {unicodedata.normalize("NFC", p): p for p in files} if sys.platform == "darwin" else {}

    def local(path):
        return spelling.get(path, path)

    try:
        index = git("--literal-pathspecs", "ls-files", "-z", "--cached", "--", *paths, *notices)
        missing = files.keys() - set(map(local, index.decode().split("\0")))
        if missing:
            names = b"".join(p.encode() + b"\0" for p in sorted(missing))
            ignored = git("check-ignore", "-z", "--stdin", data=names, optional=True)
            result["ignored"] = sorted(local(p) for p in ignored.decode().split("\0") if p)
            result["untracked"] = sorted(missing.difference(result["ignored"]))
        head = git("rev-parse", "--quiet", "--verify", "HEAD", optional=True).decode().strip()
        if not head:
            result.update(git_status="no HEAD")
            return result
        tree = {}
        # Read root notices separately, even when a deletion is already staged.
        rows = git("ls-tree", "-z", head) + git("--literal-pathspecs", "ls-tree", "-rz", head, "--", *paths)
        for row in rows.split(b"\0"):
            if row:
                info, name = row.split(b"\t", 1)
                path = local(name.decode())
                if info.startswith((b"100644 ", b"100755 ")) and _in_package(path, prefix):
                    tree[path] = info.split()[2].decode()
        # Compare raw installed bytes, even when a checkout uses CRLF or a clean filter.
        for name in sorted(files.keys() & tree.keys()):
            blob = files[name]
            if _blob_id(blob, head) != tree[name]:
                crlf = b"\0" not in blob and b"\r\n" in blob and _blob_id(blob.replace(b"\r\n", b"\n"), head) == tree[name]
                result["line_endings" if crlf else "changed"].append(name)
        result.update(git_status="checked", head=head, added=sorted(files.keys() - missing - tree.keys()),
                      deleted=sorted(tree.keys() - files.keys()))
    except (OSError, subprocess.SubprocessError, ValueError):
        result.update(git_status="unavailable")
    return result


def _context(payload):
    def measure(data):
        chars = len(data.decode())
        return dict(bytes=len(data), chars=chars, estimated_tokens=(chars + 3) // 4)

    refs, skipped = {}, []
    for path, data in sorted(payload.items()):
        if path.startswith("references/"):
            try:
                if b"\0" in data:
                    raise ValueError("binary")
                refs[path] = measure(data)
            except ValueError:
                skipped.append(path)
    skill = measure(payload.get("SKILL.md", b""))
    return dict(method="Rough estimate, 4 Unicode characters per token. Actual usage varies.",
                skill=skill, references=refs, skipped=skipped,
                references_total={k: sum(item[k] for item in refs.values()) for k in skill})


def inspect_inventory(repo, base, payload, report):
    info = _git(repo, base, payload)
    info["unreferenced"] = _unreferenced(payload)
    report.update(inventory=info, context=_context(payload))
    issues = report.setdefault("strict_issues", [])
    for key, action in (
        ("unreferenced", "Review files without detected references. Dynamic paths may be legitimate"),
        ("ignored", "Review Git-ignored package files"),
        ("untracked", "Review untracked package files"),
        ("added", "Review staged additions absent from HEAD"),
        ("changed", "Check package bytes differing from HEAD"),
        ("deleted", "Review paths present in HEAD but absent from the local package"),
        ("line_endings", "Verify line endings before packaging. CRLF differs from HEAD"),
    ):
        if info[key]:
            message = f"{action} · " + ", ".join(info[key])
            report["recommendations"].append(message)
            if key not in ("line_endings", "unreferenced") and (key != "untracked" or info["git_status"] != "no HEAD"):
                issues.append(message)
    if info["git_status"] == "unavailable":
        report["recommendations"].append("Git inventory unavailable. Verify package files against the intended commit.")


def inventory_lines(report):
    if "inventory" not in report:
        return []
    info, context = report["inventory"], report["context"]
    lines = ["", "## Package inventory",
             f"- Git · {info['git_status']} · {info['head'] or 'no commit verified'}",
             "- Git paths are repository-relative. Reference hints are skill-relative and heuristic."]
    for key in ("ignored", "untracked", "added", "changed", "deleted", "line_endings", "unreferenced"):
        if info[key]:
            lines.append(f"- {key.replace('_', ' ').title()} · " + ", ".join(f"`{p}`" for p in info[key]))
    lines.extend(["", "## Text footprint", context["method"],
                  "", "| Text | Bytes | Characters | Estimated tokens |", "|---|---:|---:|---:|"])
    for name, row in [("SKILL.md", context["skill"]), *context["references"].items(),
                      ("All UTF-8 references", context["references_total"])]:
        lines.append(f"| `{name}` | {row['bytes']} | {row['chars']} | {row['estimated_tokens']} |")
    if context["skipped"]:
        lines.append("\nSkipped binary or non-UTF-8 references · " + ", ".join(context["skipped"]))
    return lines
