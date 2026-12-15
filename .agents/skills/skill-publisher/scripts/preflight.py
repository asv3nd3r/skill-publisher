"""Read-only Git source and optional personal identity checks."""
import hashlib
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import unicodedata


_ERRORS = (OSError, ValueError, subprocess.SubprocessError)
_LOGIN = r"[a-z0-9][a-z0-9_-]{0,38}(?:\[bot\])?"
_NOREPLY = re.compile(r"[^<>\n]+ <(?:\d+\+)?(" + _LOGIN + r")@users\.noreply\.github\.com> -?\d+ [+-]\d{4}",
                      re.I | re.ASCII)
_INPUTS = re.compile(r"(?:(?:\.agents|\.claude|\.github|tests?|evals?|qa|docs|scripts|references|agents|assets)/"
                     r"|(?:SKILL|README|CHANGELOG|LICEN[CS]E|COPYING|NOTICE|requirements|pyproject|package(?:-lock)?)"
                     r"(?:[.-]|$)|(?:go\.mod|Cargo\.toml)$)", re.I)


def _git(repo, *args):
    # Preserve the user's prospective identity, but ignore repository redirects and tracing.
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_") or
           k.startswith(("GIT_AUTHOR_", "GIT_COMMITTER_", "GIT_CONFIG_"))}
    env.update(GIT_OPTIONAL_LOCKS="0", GIT_TERMINAL_PROMPT="0", GIT_NO_LAZY_FETCH="1", GIT_ALLOW_PROTOCOL="")
    command = ["git", "--no-replace-objects", "-C", str(repo), "-c", "core.fsmonitor=false",
               "-c", "core.hooksPath=" + os.devnull, *args]
    return subprocess.run(command, env=env, stdin=subprocess.DEVNULL, capture_output=True,
                          check=True, timeout=15).stdout.decode()


def _changed(repo, head):
    # Compare both index and disk to HEAD. Git status/diff can run clean filters.
    tree, index, changed = {}, {}, set()
    for row in _git(repo, "ls-tree", "--full-tree", "-rz", head).split("\0"):
        if row:
            attrs, path = row.split("\t", 1)
            mode, _, oid = attrs.split()
            tree[path] = mode, oid
    for row in _git(repo, "ls-files", "--stage", "-z").split("\0"):
        if row:
            attrs, path = row.split("\t", 1)
            mode, oid, stage = attrs.split()
            index[path] = mode, oid
            if stage != "0":
                changed.add(path)
    changed.update(p for p in tree.keys() | index.keys() if tree.get(p) != index.get(p))
    others = set(_git(repo, "ls-files", "--others", "--exclude-standard", "-z").split("\0"))
    # Walk local directories directly. Never open a path supplied by a Git object.
    pending = [repo]
    while pending:
        for file in pending.pop().iterdir():
            if file.name in {".git", ".hg", ".svn", ".venv", "venv", "node_modules", "__pycache__", ".tox"}:
                continue
            path = file.relative_to(repo).as_posix()
            if sys.platform == "darwin":
                path = unicodedata.normalize("NFC", path)
            info = file.lstat()
            if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 1024:
                changed.add(path)
            elif stat.S_ISDIR(info.st_mode):
                pending.append(file)
            elif path in tree and stat.S_ISREG(info.st_mode):
                mode, oid = tree.pop(path)
                digest = hashlib.new("sha256" if len(head) == 64 else "sha1", f"blob {info.st_size}\0".encode())
                with file.open("rb") as stream:
                    for block in iter(lambda: stream.read(65536), b""):
                        digest.update(block)
                if (mode not in {"100644", "100755"} or digest.hexdigest() != oid or
                        (os.name != "nt" and bool(info.st_mode & stat.S_IXUSR) != (mode == "100755"))):
                    changed.add(path)
            elif path in others or _INPUTS.match(path):
                changed.add(path)
    return sorted(changed | tree.keys())


def _origin(repo, slug):
    """Check effective fetch and push destinations including local URL rewrites."""
    if not slug:
        return "not requested"
    if "origin" not in _git(repo, "remote").splitlines():
        return "not configured"
    pattern = (r"(?:git@github\.com:|https://github\.com(?::443)?/|git://github\.com/"
               r"|ssh://git@github\.com(?::22)?/|ssh://git@ssh\.github\.com:443/)"
               + re.escape(slug) + r"(?:\.git)?/?")
    for flags in ([], ["--push"]):
        urls = _git(repo, "remote", "get-url", *flags, "--all", "origin").splitlines()
        if not urls or any(not re.fullmatch(pattern, url, re.I | re.ASCII) for url in urls):
            return "different"
    return "matched"


def _source(repo, slug):
    result = dict(status="UNKNOWN", detail="Local Git HEAD unavailable.", head=None)
    if not (repo / ".git").exists():
        return result
    issues = []
    try:
        head = _git(repo, "rev-parse", "--verify", "HEAD^{commit}").strip()
        if not re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", head):
            return result
        result.update(head=head, detail="Unable to verify the complete source.")
        result["committed_at"] = int(_git(repo, "log", "-1", "--no-show-signature", "--format=%ct", head))
        result["origin"] = _origin(repo, slug)
        if result["origin"] == "different":
            issues.append("Origin does not match the selected GitHub repository.")
        result["changed"] = _changed(repo, head)
        if result["changed"]:
            issues.append("Source files or index differ from HEAD.")
        if head != _git(repo, "rev-parse", "--verify", "HEAD").strip():
            issues.append("HEAD moved during verification.")
        result.update(status="PASS", detail="Index and local source match HEAD.")
    except _ERRORS:
        pass
    if issues:
        result.update(status="FAIL", detail=" ".join(issues))
    return result


def _identity(repo, head, expected):
    logins = dict.fromkeys(("head_author", "head_committer", "author", "committer"))
    try:
        if head:
            header = _git(repo, "cat-file", "commit", head).partition("\n\n")[0]
            for line in header.split("\n"):
                kind, _, ident = line.partition(" ")
                if kind in ("author", "committer") and (match := _NOREPLY.fullmatch(ident)):
                    logins["head_" + kind] = match[1]
    except _ERRORS:
        pass
    if (repo / ".git").exists():
        for role in ("author", "committer"):
            try:
                ident = _git(repo, "var", "GIT_" + role.upper() + "_IDENT").rstrip("\n")
                if match := _NOREPLY.fullmatch(ident):
                    logins[role] = match[1]
            except _ERRORS:
                pass
    roles = [key.replace("_", " ") for key, value in logins.items() if value and value.lower() != expected.lower()]
    if roles:
        return dict(status="FAIL", detail="Noreply login differs for " + ", ".join(roles) + ".", logins=logins)
    if not all(logins.values()):
        return dict(status="UNKNOWN", detail="Some identities lack a verifiable GitHub noreply login.", logins=logins)
    return dict(status="PASS", detail="HEAD and prospective noreply logins match. Metadata only.", logins=logins)


def _account(expected):
    env = dict(os.environ, GH_PROMPT_DISABLED="1", GH_NO_UPDATE_NOTIFIER="1")
    env.pop("GH_DEBUG", None)
    try:
        run = subprocess.run(["gh", "api", "user", "--hostname", "github.com", "--jq", ".login"],
                             env=env, stdin=subprocess.DEVNULL, capture_output=True, check=True, timeout=15)
        login = run.stdout.decode().strip()
        if re.fullmatch(_LOGIN, login, re.I | re.ASCII):
            if login.lower() == expected.lower():
                return dict(status="PASS", detail="GitHub CLI account matches.", login=login)
            return dict(status="FAIL", detail="GitHub CLI account differs.", login=login)
    except _ERRORS:
        pass
    return dict(status="UNKNOWN", detail="GitHub CLI account could not be verified.")


def preflight(repo: Path, slug, expected_login=None, check_account=False):
    """Compare local evidence. Only an explicitly requested account check can use the network."""
    source = _source(repo, slug)
    identity = dict(status="N/A", detail="No personal login policy supplied.")
    account = dict(status="N/A", detail="GitHub account check not requested.")
    if expected_login:
        identity = _identity(repo, source["head"], expected_login)
    if check_account:
        account = _account(expected_login) if expected_login else dict(
            status="UNKNOWN", detail="An expected login is required for an account check.")
    return dict(source=source, identity=identity, account=account)
