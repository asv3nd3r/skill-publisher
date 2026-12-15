"""Opt-in public installs in disposable projects. Never run installed skill code."""
import hashlib
import json
import os
import re
import stat
import subprocess
from pathlib import PurePosixPath


OID = re.compile(r"[0-9a-f]{40}(?:[0-9a-f]{24})?")
TARGETS = {".agents": ("Codex", "Antigravity"), ".claude": ("Claude Code",)}


def _tagged(repo, env, commit):
    # Reuse the verified local commit, but compare the *folder*, without ZIP-only notices.
    git = subprocess.run(["git", "--no-replace-objects", "-C", str(repo), "ls-tree",
                          "--full-tree", "-rz", commit], env=env, timeout=20,
                         stdin=subprocess.DEVNULL, capture_output=True, check=True)
    files = {}
    for row in git.stdout.split(b"\0"):
        if row:
            attrs, path = row.split(b"\t", 1)
            mode, _, oid = attrs.decode().split()
            files[PurePosixPath(path.decode())] = (mode, oid)
    entry, = (p for p in files if p.name == "SKILL.md")
    result = {}
    for path, (mode, oid) in files.items():
        if path.is_relative_to(entry.parent):
            if mode not in ("100644", "100755"):
                raise ValueError()
            result[path.relative_to(entry.parent).as_posix()] = oid
    return entry.as_posix(), result


def _regular(path, directory=False):
    info = path.lstat()
    valid = stat.S_ISDIR if directory else stat.S_ISREG
    if not valid(info.st_mode) or getattr(info, "st_file_attributes", 0) & 1024:
        raise ValueError()
    return info.st_size


def _compare(project, path, expected, commit):
    folder = project
    for part in PurePosixPath(path).parts:
        folder /= part
        _regular(folder, directory=True)
    total, actual, pending = 0, {}, [folder]
    while pending:
        for item in pending.pop().iterdir():
            if stat.S_ISDIR(item.lstat().st_mode):
                _regular(item, directory=True)
                pending.append(item)
                continue
            total += _regular(item)
            if total > 64 * 1024 * 1024:
                raise ValueError()
            data = item.read_bytes()
            if commit:
                algo = "sha1" if len(commit) == 40 else "sha256"
                digest = hashlib.new(algo, f"blob {len(data)}\0".encode() + data)
            else:
                digest = hashlib.sha256(data)
            actual[item.relative_to(folder).as_posix()] = digest.hexdigest()
    missing = sorted(expected.keys() - actual.keys())
    extra = sorted(actual.keys() - expected.keys())
    changed = sorted(k for k in expected.keys() & actual.keys() if expected[k] != actual[k])
    return dict(path=path, files=len(actual), bytes=total, missing=missing, extra=extra,
                changed=changed, status="different" if missing or extra or changed else "match")


def _install(command, env, project, report, result, entry, expected, ref=None, commit=None):
    slug, name = report["repository"], report["name"]
    source = f"{slug}@{ref}" if ref else slug
    if ref and not re.fullmatch(r"v?[0-9]+(?:\.[0-9]+)+(?:-[a-zA-Z0-9.-]+)?", ref):
        source = f"https://github.com/{slug}/tree/{ref}"
    result.update(source=source, clients={})
    project.mkdir()
    args = ["add", source] + (["--skill", name] if ref else [])
    targets = report.get("targets", ["codex", "claude-code", "antigravity"])
    args += ["-a", *targets, "--copy", "-y", "--no-config", "--no-telemetry"]
    done = subprocess.run(command + args, cwd=project, env=env, timeout=90,
                          stdin=subprocess.DEVNULL, capture_output=True)
    result["exit_code"] = done.returncode
    if done.returncode:
        if re.search(rb"Remote branch .* not found|No skills found|No matching skills",
                     done.stdout + done.stderr, re.I):
            result["status"] = "failed"
        result["reason"] = "Skills CLI could not install the GitHub source."
        return
    result["reason"] = "Missing or unsupported Skills CLI lock evidence."
    lock = project / "skills-lock.json"
    if _regular(lock) > 1024 * 1024:
        return
    data = json.loads(lock.read_bytes())
    if data["version"] != 2:
        return
    result.update(status="failed", reason="Inconsistent Skills CLI lock evidence.")
    if set(data["skills"]) != {name}:
        return
    actual = data["skills"][name]
    if not isinstance(actual, dict) or not OID.fullmatch(actual.get("commit", "")):
        return
    result["commit"] = actual["commit"]
    fields = dict(source=slug, sourceType="github", skillPath=entry, installMode="copy", ref=ref)
    if any(actual.get(k) != v for k, v in fields.items()) or (commit and actual["commit"] != commit):
        return
    result["reason"] = "Unexpected or incomplete installation folder."
    for prefix, clients in TARGETS.items():
        clients = [c for c in clients if c.lower().replace(" ", "-") in targets]
        if not clients:
            continue
        item = _compare(project, f"{prefix}/skills/{name}", expected, commit)
        result["clients"].update(dict.fromkeys(clients, item))
    del result["reason"]
    if all(c["status"] == "match" for c in result["clients"].values()):
        result["status"] = "passed"
    elif not ref:
        result["status"] = "different"


def public_install(command, env, root, repo, report):
    """Use the launcher's isolated home and explicit GitHub slug, never README shell text."""
    slug, name, tag = report["repository"], report["name"], report.get("tag", {})
    checks = report["checks"]
    result = checks["public"] = dict(status="unavailable", version=checks["skills"].get("version"))
    if (not re.fullmatch(r"[a-zA-Z0-9][\w-]*/[\w-][\w.-]*", slug or "", re.ASCII)
            or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", name)):
        report["blockers"].append("Public installs need a valid GitHub owner/repo and skill name.")
        return
    # The CLI can retry an HTTPS failure over SSH, overriding GIT_ALLOW_PROTOCOL.
    env = {k: v for k, v in env.items() if k.upper() in {
        "PATH", "SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT", "LANG", "LC_ALL", "CI", "NO_COLOR",
        "GH_PROMPT_DISABLED", "GH_NO_UPDATE_NOTIFIER", "DISABLE_TELEMETRY", "DO_NOT_TRACK",
        "NPM_CONFIG_OFFLINE", "NPM_CONFIG_CACHE", "NPM_CONFIG_UPDATE_NOTIFIER", "NPM_CONFIG_FETCH_RETRIES"}}
    env.update({k: str(root / "home") for k in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA",
                "XDG_CONFIG_HOME", "CODEX_HOME", "GH_CONFIG_DIR", "TEMP", "TMP", "TMPDIR")})
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_ALLOW_PROTOCOL="https",
               GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0", GIT_NO_LAZY_FETCH="1",
               GIT_SSH_COMMAND="false", GIT_CONFIG_COUNT="1", SKILLS_CLONE_TIMEOUT_MS="30000",
               GIT_CONFIG_KEY_0="credential.helper", GIT_CONFIG_VALUE_0="",
               NPM_CONFIG_GLOBALCONFIG=str(root / "home" / "global-npmrc"))
    for key in ("tagged", "default"):
        item = result[key] = {"status": "unavailable"}
        try:
            ref = commit = None
            if key == "tagged":
                ref, commit = tag["name"], tag["commit"]
                if not OID.fullmatch(commit) or not re.fullmatch(r"\w[\w.+-]{0,119}", ref, re.ASCII) or ".." in ref:
                    raise ValueError()
                entry, expected = _tagged(repo, env, commit)
                tagged = expected
            else:
                entry = report["entries"][0]
                expected = {k: v["sha256"] for k, v in report["folder_index"].items()}
            _install(command, env, root / ("public " + key), report, item, entry, expected, ref, commit)
            if (key == "default" and item["status"] in ("passed", "different")
                    and result["tagged"]["status"] == "passed" and item["commit"] == tag["commit"]):
                paths = {c["path"] for c in item["clients"].values()}
                if any(_compare(root / "public default", path, tagged, tag["commit"])["status"] != "match"
                       for path in paths):
                    item.update(status="different", reason="Same public commit installed different files.")
                    report.setdefault("strict_issues", []).append(item["reason"])
        except (OSError, ValueError, KeyError, TypeError, RecursionError, subprocess.SubprocessError):
            item.setdefault("reason", "Could not verify the local reference or complete the install.")
        if item["status"] == "failed":
            report["blockers"].append(f"Public {key} installation failed verification. Review the lock and files.")
        elif item["status"] == "unavailable":
            report["recommendations"].append(f"Public {key} installation unverified. Check Git, network and CLI.")
        elif item["status"] == "different":
            reason = item.get("reason", "Default branch installation differs from the local skill folder.")
            report["recommendations"].append(reason)
    states = {result[key]["status"] for key in ("tagged", "default")}
    result["status"] = next(s for s in ("failed", "unavailable", "different", "passed") if s in states)


def public_lines(report):
    """Indented details for the optional checks section."""
    lines = []
    for key, baseline in (("tagged", "local tag"), ("default", "local skill folder")):
        item = report["checks"].get("public", {}).get(key)
        if item:
            lines.append(f"  - {key} vs {baseline} · {item['status']} · `{item.get('source', 'unverified')}`"
                         f" · {item.get('commit', 'no commit recorded')}")
            if "reason" in item:
                lines.append("    - " + item["reason"])
            for client, check in item.get("clients", {}).items():
                lines.append(f"    - {client} · `{check['path']}` · {check['status']} · {check['files']} files")
    return lines
