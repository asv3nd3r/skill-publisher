"""Inspect and package one skill. Only probe executes a trusted packaged script."""
import argparse
import ast
import os
import shutil
import subprocess
import tempfile
import urllib.request
import zlib
import hashlib
import io
import json
import posixpath
import re
import stat
import sys
import unicodedata
import zipfile
from pathlib import Path, PurePosixPath
from urllib.parse import unquote, urlsplit

# -I omits the script directory. Load only the adjoining publisher modules.
_bytecode = sys.dont_write_bytecode
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    from frontmatter import parse_frontmatter
    from inventory import NOTICES, RUNTIME, inspect_inventory, inventory_lines
    import gate
    from ci_snapshot import inspect_run
    from preflight import preflight
    from resources import inspect_resources
    from package_checks import inspect_scripts, probe, valid_suite
    from readme_pair import inspect_pair, visible_markdown, zip_targets
    from remote import public_install, public_lines
finally:
    sys.path.pop(0)
    sys.dont_write_bytecode = _bytecode

VERSION = "0.8.1"
SKILLS_VERSION = "1.11.0"

SKIP = {".git", ".hg", ".svn", ".venv", "venv", "node_modules", "__pycache__", ".tox"}
PRIVATE = re.compile(rb"-----BEGIN (?:[A-Z]+ )?PRIVATE KEY-----|gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[\w]{45,}|AKIA[A-Z0-9]{16}")
HOME = re.compile(rb"(?:/(?:Users|home)/[^/\s]+/|[a-zA-Z]:\\Users\\[^\\\s]+\\)")
CLIENTS = {"Codex": ".agents/skills/", "Claude Code": ".claude/skills/", "Antigravity": ".agents/skills/"}
LIMIT = 64 * 1024 * 1024


def digest(data):
    return hashlib.sha256(data).hexdigest()


def walk(root, errors):
    """Inventory without descending into links, junctions or dependency caches."""
    for p in sorted(root.iterdir()):
        mode = p.lstat()
        if stat.S_ISLNK(mode.st_mode) or getattr(mode, "st_file_attributes", 0) & 1024:
            errors.append(f"Link or reparse point excluded at {p.name}")
        elif stat.S_ISDIR(mode.st_mode):
            if p.name not in SKIP:
                yield from walk(p, errors)
            else:
                yield p, None
        elif stat.S_ISREG(mode.st_mode):
            yield p, mode.st_size
        else:
            errors.append(f"Special file excluded at {p.name}")


def portable(parts):
    for part in parts:
        if (part.startswith(".") or part.endswith((" ", ".")) or
                re.search(r'[<>:"/\\|?*\x00-\x1f]', part) or
                re.fullmatch(r"con|prn|aux|nul|com[1-9]|lpt[1-9]", part.split(".")[0], re.I)):
            return False
    return True


def meaningful(text):
    return any(re.search(r"[\w]", line) for line in text.splitlines() if not line.lstrip().startswith("#"))


def test_sources(files, repo):
    tests, scenarios = [], []
    for path, size in files.items():
        if not size or size > 2**20 or not path.startswith(("tests/", "test/", "qa/", "evals/")):
            continue
        suffix = Path(path).suffix.lower()
        if suffix == ".json" and path.startswith("evals/"):
            try:
                data = json.loads((repo / path).read_bytes())
                rows = data.get("evals") if isinstance(data, dict) else data
                if isinstance(rows, list) and rows and all(
                        isinstance(row, dict) and str(row.get("input") or row.get("prompt") or "").strip()
                        and str(row.get("output") or row.get("expected_output") or "").strip() for row in rows):
                    scenarios.append(path)
            except (ValueError, RecursionError):
                continue
        elif suffix in {".py", ".js", ".cjs", ".mjs", ".ts", ".sh", ".ps1", ".go", ".rs"}:
            text = (repo / path).read_bytes().decode("utf-8-sig", errors="replace")
            if any(line.strip() and not line.lstrip().startswith(("#", "//")) for line in text.splitlines()):
                tests.append(path)
    return tests, scenarios


def read_docs(files, errors, advice, repo):
    docs = {}
    for key in ("README.md", "README.ru.md", "CHANGELOG.md"):
        if files.get(key):
            if files[key] > 2**20:
                errors.append(f"{key} exceeds the 1 MiB document limit.")
                continue
            data = (repo / key).read_bytes()
            screen(data, key, errors, advice)
            try:
                docs[key] = data.decode("utf-8-sig")
            except UnicodeDecodeError:
                errors.append(f"Save {key} as UTF-8 text.")
        elif key != "README.ru.md":
            advice.append(f"Add a nonempty {key} before publication.")
    readme = docs.get("README.md", "")
    pair = inspect_pair(readme, docs.get("README.ru.md", ""))
    readme = visible_markdown(readme)
    tests, scenarios = test_sources(files, repo)
    workflows = [f for f, n in files.items() if n is not None and re.fullmatch(r"\.github/workflows/[^/]+\.ya?ml", f)]
    checks = {
        "install": r"npx skills add |(?:copy|extract|unzip|install) .{0,100}skills?/",
        "requirements": r"requirements|prerequisites|dependencies|no runtime|\brequires?\b|\b(?:python|node(?:\.js)?)\s*\d+\.\d+\+",
        "example prompt": r"^> \S|^ *```(?:text|prompt|plaintext)?[ \t]*\r?\n[ \t]*(?:use|please|audit|check|find|help|review|\$[\w-]+)\b", "measurement": r"\d+(?:\.\d+)?\s*(?:%|bytes?|[km]i?b\b|tokens?|files?\b)",
        "limits": r"limitations?|limits?|trade-offs?|never |does not |cannot ",
        "test command": r"(?:python3?|node|npm|cargo|go|pytest|bash) .*test",
        "ZIP mention": r"\bzip\b", "manual paths": r"<details>",
        "license link": r"\]\((?:\./)?licen[cs]e", "changelog link": r"\]\((?:\./)?changelog",
    }
    signals = {k: bool(re.search(v, readme, re.I | re.M)) for k, v in checks.items()}
    for key, found in signals.items():
        if not found:
            advice.append(f"Review README coverage of {key}.")
    if not tests and not scenarios:
        advice.append("Add repeatable tests or document a manual scenario.")
    if not workflows:
        advice.append("Consider a CI workflow for the documented tests.")
    placeholders = bool(re.search(r"<(?:owner|repo|asset|skill name)>|\[TODO:|\byour-(?:org|user(?:name)?|owner)/your-repo(?:sitory)?\b", readme, re.I))
    if readme:
        for target in re.findall(r"\]\(([^)\s#]+)(?:#[^)\s]*)?\)", readme):
            if re.match(r"[\w+.-]+:|/", target):
                continue
            path = posixpath.normpath(unquote(target))
            if path != "." and path not in files and not any(k.startswith(path + "/") for k in files):
                advice.append(f"Check missing README link target {path}.")
    workflow_signals = {}
    for path in workflows:
        if files[path] > 2**20:
            advice.append(f"Review large workflow manually at {path}.")
            continue
        data = (repo / path).read_bytes()
        screen(data, path, errors, advice)
        content = re.sub(r"(?m)(?:^|[ \t]+)#.*$", "", data.decode("utf-8-sig"))
        command = (r"(?im)^[ \t]*(?:-?[ \t]*run:[ \t]*)?(?:pytest\b|go test\b|"
                   r"(?:python[0-9.]*|node|npm|cargo|bash|pwsh)\s+[^\n]*(?:test|smoke|qa/|evals/))")
        workflow_signals[path] = {
            "runner_mentions": sorted(set(re.findall(r"(?:windows|ubuntu|macos)-(?:latest|[\d.]+)", content))),
            "test_command": bool(re.search(command, content)),
            "jobs": bool(re.search(r"(?m)^\s*['\"]?jobs['\"]?:", content)),
            "read_contents": bool(re.search(r"contents:\s*read\b", content)),
        }
        if not workflow_signals[path]["test_command"]:
            advice.append(f"Check which tests run in {path}.")
    return readme, docs.get("CHANGELOG.md", ""), dict(
        readme_pair=pair, readme_signals=signals, has_readme=meaningful(readme), readme_placeholders=placeholders,
        test_files=tests, scenario_files=scenarios, workflows=workflows, workflow_signals=workflow_signals)


def screen(data, path, errors, advice):
    if PRIVATE.search(data):
        errors.append(f"Possible credential in {path}. Review and remove before packaging.")
    if HOME.search(data):
        advice.append(f"Inspect a possible personal path in {path}.")


def collect(repo, files, base, errors, advice):
    payload, seen = {}, {}
    total = 0
    for path, size in files.items():
        rel = PurePosixPath(path)
        notice = len(rel.parts) == 1 and NOTICES.fullmatch(path)
        if not notice:
            if not rel.is_relative_to(base):
                continue
            rel = rel.relative_to(base)
        name = rel.as_posix()
        if size is None or (base == PurePosixPath(".") and not notice and name != "SKILL.md" and rel.parts[0] not in RUNTIME):
            if base != PurePosixPath(".") or rel.parts[0] in RUNTIME:
                errors.append(f"Remove dependency or cache directory {path} from the install.")
            continue
        suite = (base != PurePosixPath(".") and len(rel.parts) == 2
                 and rel.parts[0] == "evals" and rel.suffix == ".json")
        if not (suite or notice or name == "SKILL.md" or NOTICES.fullmatch(name) or
                (len(rel.parts) >= 2 and rel.parts[0] in RUNTIME)):
            errors.append(f"Unclassified install file {path}. Review and move outside the skill or into a runtime folder.")
            continue
        if (not portable(rel.parts) or set(x.lower() for x in rel.parts) & {"tests", "test", "bench", "fixtures"} or
                rel.suffix.lower() in {".pem", ".key", ".p12", ".pfx", ".pyc", ".zip", ".log"} or
                rel.name.lower() in {"credentials.json", "id_rsa", "id_ed25519", "secrets.json", "thumbs.db"}):
            errors.append(f"Remove or rename nonportable, private or development file {path}.")
            continue
        total += size
        if total > LIMIT:
            errors.append("Candidate exceeds the 64 MiB in-memory packaging limit.")
            break
        data = (repo / path).read_bytes()
        screen(data, path, errors, advice)
        if suite and (len(data) > 2**20 or not valid_suite(data)):
            errors.append(f"Expected a nonempty JSON evaluation suite up to 1 MiB at {path}.")
            continue
        for prefix in [rel, *rel.parents]:
            key = unicodedata.normalize("NFC", str(prefix)).casefold()
            if seen.setdefault(key, prefix) != prefix:
                errors.append(f"Case or Unicode collision at {path}.")
        if name in payload and payload[name] != data:
            errors.append(f"Different copies of {name} would collide.")
        payload[name] = data
    if not any(re.match(r"^(?:LICEN[CS]E|COPYING)\b", k, re.I) and v.strip() for k, v in payload.items()):
        errors.append("Supply a nonempty LICENSE or COPYING file for distribution.")
    for k, data in payload.items():
        if NOTICES.fullmatch(k) and re.fullmatch(rb"(?i)\s*(?:tbd|todo|placeholder)[.!]?\s*", data):
            errors.append(f"Replace the placeholder notice in {k}.")
    return payload


def inspect_skill(payload, body, readme, name, errors, advice):
    clients = {}
    for client, path in CLIENTS.items():
        rows = [line for line in readme.splitlines() if client.lower() in line.lower()]
        cmd = ("$" if client == "Codex" else "/") + name
        clients[client] = any(path in row and cmd in row for row in rows)
        if not clients[client]:
            advice.append(f"Document or verify {client} project path {path} and invocation {cmd}.")
    if "agents/openai.yaml" in payload:
        ui = payload["agents/openai.yaml"].decode("utf-8")
        if "default_prompt:" in ui and "$" + name not in ui:
            advice.append("Check the name in the Codex default prompt.")
    tools = {".py": "Python", ".cjs": "Node.js", ".mjs": "Node.js", ".js": "Node.js",
             ".sh": "shell", ".ps1": "PowerShell"}
    inferred = {tools[Path(f).suffix] for f in payload if f.startswith("scripts/") and Path(f).suffix in tools}
    inferred.update(tool for tool in ("ffmpeg", "ffprobe", "docker", "curl", "git", "npx")
                    if re.search(r"\b" + tool + r"\b", body, re.I))
    requirements = [line.strip() for line in readme.splitlines() if not PRIVATE.search(line.encode()) and re.match(
        r"^\W*(requirements|prerequisites|dependencies)\b", line, re.I)]
    for tool in sorted(inferred):
        if tool.lower() not in readme.lower():
            advice.append(f"Check whether {tool} is required and document it if so.")
    imports = set()
    for path, data in payload.items():
        if not path.startswith("scripts/"):
            continue
        if path.endswith(".py"):
            try:
                tree = ast.parse(data)
            except (SyntaxError, ValueError, RecursionError):
                advice.append(f"Check {path} with its declared Python version. Local parsing failed.")
                continue
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    imports.update(x.name.split(".")[0] for x in node.names)
                elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
                    imports.add(node.module.split(".")[0])
        elif path.endswith((".js", ".cjs", ".mjs")):
            imports.update(re.findall(r"""(?:require\(\s*|from\s+|import\s+)['"]([@\w:/.-]+)['"]""",
                                      data.decode("utf-8", errors="replace")))
    return dict(import_hints=sorted(imports), client_rows=clients, runtime_hints=sorted(inferred), requirements_lines=requirements,
                manifests=[f for f in payload if Path(f).name in {"package.json", "requirements.txt", "pyproject.toml", "Cargo.toml", "go.mod"}])


def asset_name(downloads, name, override, report):
    links = sorted({filename for _, filename in downloads})
    if not override and len(links) == 1 and safe_asset(links[0]):
        return links[0]
    asset = override or name + ".zip"
    if links and links != [asset]:
        report["repository_conflict"] = True
        report["recommendations"].append("Check the README download links against the candidate filename. Set --asset if needed.")
    return asset


def safe_asset(filename):
    return re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,119}\.zip", filename) and portable((filename,))


def valid_version(version):
    token = r"[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*"
    return (len(version) <= 119 and re.fullmatch(
        rf"[0-9]+\.[0-9]+\.[0-9]+(?:-{token})?(?:\+{token})?", version)
        and not any(re.fullmatch(r"0[0-9]+", p) for p in version.split("+")[0].replace("-", ".", 1).split(".")))


def version_key(version):
    core, _, suffix = version.partition("+")[0].partition("-")
    parts = tuple((0, int(p)) if p.isdecimal() else (1, p) for p in suffix.split("."))
    return tuple(map(int, core.split("."))), not suffix, parts


def audit(repo, version=None, asset=None, slug=None):
    errors, advice = [], []
    files = {p.relative_to(repo).as_posix(): n for p, n in walk(repo, errors)}
    entries = [p for p in files if PurePosixPath(p).name == "SKILL.md"]
    readme, log, evidence = read_docs(files, errors, advice, repo)
    report = dict(publisher_version=VERSION, comparisons={}, strict_issues=[],
                  checks={k: {"status": "not run"} for k in ("gh", "skills", "public")},
                  entries=entries, blockers=errors, recommendations=advice, **evidence)
    if len(entries) != 1:
        errors.append(f"Expected one SKILL.md, found {len(entries)}.")
        return report, {}
    base = PurePosixPath(entries[0]).parent
    payload = collect(repo, files, base, errors, advice)
    try:
        text = payload.get("SKILL.md", b"").decode("utf-8").replace("\r\n", "\n")
    except UnicodeDecodeError:
        errors.append("Save SKILL.md as UTF-8 text.")
        return report, {}
    fields, body = parse_frontmatter(text, errors, advice, extensions=report["strict_issues"])
    name, desc = fields["name"], fields["description"]
    if base != PurePosixPath(".") and name != base.name:
        errors.append(f"Folder {base.name} and frontmatter name differ.")
    if not portable((name,)):
        errors.append("Choose a portable skill folder name.")
    if base != PurePosixPath(".agents/skills") / name:
        advice.append("Check actual installer discovery and copied files for this nonstandard layout.")
    if base == PurePosixPath("."):
        advice.append("Root layout. The ZIP filters repository files that directory installers may copy.")
    if base != PurePosixPath(".") and not any(
            PurePosixPath(f).parent == base and NOTICES.fullmatch(PurePosixPath(f).name)
            and not PurePosixPath(f).name.lower().startswith("notice") for f in files):
        advice.append("A folder-only install misses the repository license. Check notices for that channel.")
    inspect_resources(payload, files, base, errors, advice)
    report["resource_checks"] = inspect_scripts(payload, errors, advice)
    if report["resource_checks"]["eval_files"]:
        advice.append("Review bundled evaluation data for sensitive examples and installation cost.")
    report.update(inspect_skill(payload, body, readme, name, errors, advice))
    report["has_scripts"] = any(k.startswith("scripts/") for k in payload)
    report["version_command"] = any(
        re.search(r"(?:^|[\s/`\"'])" + re.escape(k) + r"[\"']?\s+--version\b",
                  (body + "\n" + readme).replace("\\", "/"))
        for k in payload if k.startswith("scripts/"))
    headings = re.findall(r"^##[ \t]+([^\n]+)\n?(.*?)(?=^##[ \t]+|\Z)", log, re.M | re.S)
    sections = []
    for heading, details in headings:
        if re.match(r"\[?v?[0-9]", heading):
            match = re.fullmatch(r"(?:\[v?([^\]]+)\]|v?([^\s\[\]]+))(?:\s+.*)?", heading)
            sections.append(((match[1] or match[2]) if match else "", details))
    parsed = [(v, body_text) for v, body_text in sections if valid_version(v)]
    keys = [version_key(v) for v, _ in parsed]
    if len(parsed) != len(sections) or any(a <= b for a, b in zip(keys, keys[1:])):
        report["strict_issues"].append("Use unique semantic versions in descending order in CHANGELOG.md.")
    latest = parsed[0][0] if parsed else None
    report["has_release_notes"] = bool(parsed and meaningful(parsed[0][1]))
    if version and keys and version_key(version) < max(keys):
        errors.append("Candidate version is older than the latest changelog entry.")
    if version and version != latest:
        advice.append("Reconcile the requested version with the latest changelog entry before publishing.")
    notes = next((s.strip() for v, s in sections if v == version), "")
    if PRIVATE.search(text.encode()):
        desc = "[redacted]"
    if PRIVATE.search(notes.encode()):
        notes = "[redacted]"
    report["repository_conflict"] = False
    report["asset"] = asset_name(zip_targets(readme), name, asset, report)
    report.update(name=name, description=desc, instruction_lines=len(body.splitlines()), latest_changelog=latest,
                  candidate_version=version, changes=notes, package_bytes=sum(map(len, payload.values())),
                  skill_tree_files=sum(n is not None and PurePosixPath(f).is_relative_to(base) for f,n in files.items()),
                  skill_tree_bytes=sum(n or 0 for f,n in files.items() if PurePosixPath(f).is_relative_to(base)),
                  files={f:dict(bytes=len(b), sha256=digest(b)) for f,b in sorted(payload.items())})
    inspect_standard(report, readme, text, fields, slug, base, files, repo)
    inspect_inventory(repo, base, payload, report)
    if report["package_bytes"] > 1024**2:
        advice.append("Review the largest files and whether every installation needs them.")
    return report, payload


def build(name, payload):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        for path, data in sorted(payload.items()):
            info = zipfile.ZipInfo(f"{name}/{path}")
            info.create_system = 3
            mode = 0o755 if path.startswith("scripts/") and data.startswith(b"#!") else 0o644
            info.external_attr = (stat.S_IFREG | mode) << 16
            archive.writestr(info, data, compress_type=zipfile.ZIP_STORED)
    return buf.getvalue()


def file_index(payload):
    return {path: {"bytes": len(data), "sha256": digest(data)}
            for path, data in sorted(payload.items())}


def compare(expected, actual):
    missing = sorted(expected.keys() - actual.keys())
    extra = sorted(actual.keys() - expected.keys())
    changed = sorted(k for k in expected.keys() & actual.keys() if expected[k] != actual[k])
    return dict(status="different" if missing or extra or changed else "match",
                missing=missing, extra=extra, changed=changed,
                matched_files=len(actual) - len(extra) - len(changed))


def folder_index(folder):
    if not folder.is_dir():
        raise ValueError("Installation folder not found.")
    result, errors, total = {}, [], 0
    for path, size in walk(folder, errors):
        key = path.relative_to(folder).as_posix()
        if size is None:
            errors.append("Skipped dependency, cache or VCS directory at " + key)
            continue
        total += size
        if total > LIMIT:
            raise ValueError("Installation exceeds 64 MiB.")
        result[key] = dict(bytes=size, sha256=digest(path.read_bytes()))
    if errors:
        raise ValueError("Incomplete installation inventory. " + errors[0])
    return result


def archive_files(raw, name):
    """Read bounded regular members only. Never extract a supplied archive."""
    payload, seen, total = {}, set(), 0
    prefix = name + "/"
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        if len(archive.infolist()) > 10000:
            raise ValueError("too many ZIP entries")
        for info in archive.infolist():
            path = info.filename
            kind = stat.S_IFMT(info.external_attr >> 16)
            key = unicodedata.normalize("NFC", path.rstrip("/")).casefold()
            if (path != info.orig_filename or key in seen or not path.startswith(prefix)
                    or info.flag_bits & 1 or info.compress_type not in (0, 8)
                    or kind not in (0, stat.S_IFREG, stat.S_IFDIR)):
                raise ValueError("invalid root, duplicate, unsafe or unsupported ZIP entry")
            seen.add(key)
            rel = path[len(prefix):]
            parts = rel.removesuffix("/").split("/")
            if rel and ("" in parts or not portable(parts)):
                raise ValueError("unsafe member path")
            if info.is_dir():
                if info.file_size or kind == stat.S_IFREG:
                    raise ValueError("invalid ZIP directory")
                continue
            if kind == stat.S_IFDIR:
                raise ValueError("invalid ZIP member")
            total += info.file_size
            if total > LIMIT:
                raise ValueError("uncompressed ZIP exceeds 64 MiB")
            payload[rel] = archive.read(info)
        directories = {prefix + str(parent) + "/" for p in payload
                       for parent in PurePosixPath(p).parents if parent != PurePosixPath(".")}
        if payload:
            directories.add(prefix)
        for item in archive.infolist():
            if item.is_dir() and item.filename not in directories:
                raise ValueError("empty or unexpected ZIP directory")
        if not payload:
            raise ValueError("empty ZIP")
    return payload


ZIP_ERRORS = (zipfile.BadZipFile, ValueError, RuntimeError, OSError, EOFError, zlib.error)


def verify(raw, report, payload):
    try:
        observed = archive_files(raw, report["name"])
    except ZIP_ERRORS as exc:
        report["blockers"].append(f"ZIP verification failed ({exc}).")
        return
    delta = compare(file_index(payload), file_index(observed))
    report["comparisons"]["candidate_vs_package"] = delta
    if delta["status"] != "match":
        report["blockers"].append("ZIP content differs from the candidate. See the file comparison.")
        return
    report["verified_zip"] = dict(bytes=len(raw), sha256=digest(raw), matched_files=len(observed))


class GitHubRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        url = urlsplit(newurl)
        if url.scheme != "https" or url.netloc not in {
            "github.com", "api.github.com", "release-assets.githubusercontent.com",
            "objects.githubusercontent.com"
        }:
            raise ValueError("Unexpected GitHub redirect.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def download(url, limit):
    req = urllib.request.Request(url, headers={"User-Agent": "skill-publisher/" + VERSION})
    with urllib.request.build_opener(GitHubRedirect).open(req, timeout=20) as response:
        data = response.read(limit + 1)
    if len(data) > limit:
        raise ValueError("Download exceeds the input limit.")
    return data


def latest_release(slug, asset):
    meta = json.loads(download(f"https://api.github.com/repos/{slug}/releases/latest", 4 << 20))
    items = [a for a in meta["assets"] if a["name"] == asset]
    if len(items) != 1:
        raise ValueError(f"Expected a single release asset named {asset}.")
    item = items[0]
    tag = meta["tag_name"]
    if not re.fullmatch(r"\w[\w.+-]{0,119}", tag, re.ASCII) or ".." in tag:
        raise ValueError("Unsupported release tag. Supply the archive locally.")
    raw = download(f"https://github.com/{slug}/releases/download/{tag}/{asset}", 2 * LIMIT)
    if item.get("digest") and item["digest"] != "sha256:" + digest(raw):
        raise ValueError("Release digest mismatch.")
    return raw, tag, bool(item.get("digest"))


def git_output(repo, *args):
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    env.update(GIT_OPTIONAL_LOCKS="0", GIT_TERMINAL_PROMPT="0", GIT_NO_LAZY_FETCH="1", GIT_ALLOW_PROTOCOL="")
    result = subprocess.run(["git", "--no-replace-objects", "-C", str(repo), *args],
                            capture_output=True, env=env, timeout=20, stdin=subprocess.DEVNULL)
    if result.returncode:
        raise ValueError("Cannot read requested local Git revision.")
    return result.stdout


def tag_index(repo, tag, name):
    if not re.fullmatch(r"[\w.+-]{1,120}", tag, re.ASCII) or ".." in tag:
        raise ValueError("Unsupported tag name.")
    if not (repo / ".git").exists() or git_output(repo, "rev-parse", "--show-prefix").strip():
        raise ValueError("Use the repository root for tag comparison.")
    commit = git_output(repo, "rev-parse", "--verify", "refs/tags/" + tag + "^{commit}").decode().strip()
    tree = {}
    for row in git_output(repo, "ls-tree", "-rz", commit).split(b"\0"):
        if row:
            attrs, path = row.split(b"\t", 1)
            mode, kind, oid = attrs.decode().split()
            tree[PurePosixPath(path.decode())] = (mode, oid)
    entries = [p for p in tree if p.name == "SKILL.md"]
    if len(entries) != 1:
        raise ValueError("Expected a single tagged SKILL.md.")
    base = entries[0].parent
    if base != PurePosixPath(".") and base.name != name:
        raise ValueError("Tagged skill folder name differs.")
    result = {}
    for path, (mode, oid) in tree.items():
        if len(path.parts) == 1 and NOTICES.fullmatch(path.name):
            key = path.name
        elif path.is_relative_to(base):
            rel = path.relative_to(base)
            if base == PurePosixPath(".") and rel.parts[0] not in RUNTIME and rel.name != "SKILL.md":
                continue
            key = rel.as_posix()
        else:
            continue
        if mode not in {"100644", "100755"} or result.setdefault(key, oid) != oid:
            raise ValueError("Unsupported object or conflicting notices in tag.")
    return commit, result


def git_hashes(payload, commit):
    algorithm = "sha256" if len(commit) == 64 else "sha1"
    return {k: hashlib.new(algorithm, f"blob {len(v)}\0".encode() + v).hexdigest()
            for k, v in payload.items()}


def read_zip(path):
    if not path.is_file() or path.stat().st_size > 2 * LIMIT:
        raise ValueError("Expected a regular ZIP file up to 128 MiB.")
    return path.read_bytes()


def compare_states(args, repo, report, payload):
    comparisons = report["comparisons"]
    advice = report["recommendations"]
    tag = args.tag
    release = None
    if args.published_zip or args.latest:
        if args.latest:
            raw, tag, checked = latest_release(args.repo, report["asset"])
            filename = report["asset"]
        else:
            raw, checked = read_zip(args.published_zip), False
            filename = args.published_zip.name
        release = archive_files(raw, report["name"])
        index = file_index(release)
        report["published"] = dict(source="GitHub latest" if args.latest else "supplied ZIP",
                                   tag=tag, asset=filename, bytes=len(raw), sha256=digest(raw),
                                   digest_verified=True if checked else None, files=len(index), unpacked_bytes=sum(map(len, release.values())))
        comparisons["published_vs_package"] = compare(report["files"], index)
        if filename != report["asset"]:
            advice.append("The supplied release filename differs from the planned download name.")
        if comparisons["published_vs_package"]["status"] == "different":
            advice.append("Published files differ from the local package. Review the paths and release version.")
    if tag:
        if report["latest_changelog"] != tag.removeprefix("v"):
            advice.append("Compare the release tag with the latest changelog entry.")
        if (report["candidate_version"] and valid_version(tag.removeprefix("v"))
                and version_key(report["candidate_version"]) < version_key(tag.removeprefix("v"))):
            report["blockers"].append("Candidate version is older than the supplied release tag.")
        if report["candidate_version"] == tag.removeprefix("v"):
            advice.append("This version already has a release tag. Use it only for verification.")
        try:
            commit, tagged = tag_index(repo, tag, report["name"])
            report["tag"] = dict(name=tag, commit=commit, status="verified")
            comparisons["package_vs_tag"] = compare(tagged, git_hashes(payload, commit))
            if release is not None:
                delta = compare(tagged, git_hashes(release, commit))
                comparisons["published_vs_tag"] = delta
                if delta["status"] != "match":
                    advice.append("The release archive differs from the local tag. Investigate before distribution.")
        except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
            report["tag"] = dict(name=tag, status="unverified", reason=str(exc))
            advice.append("Local Git tag comparison unavailable. No tag match established.")
    if args.installed:
        installed = folder_index(args.installed)
        report["installed"] = dict(files=len(installed), bytes=sum(x["bytes"] for x in installed.values()),
                                   folder_matches=args.installed.name == report["name"])
        comparisons["installed_vs_folder"] = compare(report["folder_index"], installed)
        comparisons["installed_vs_package"] = compare(report["files"], installed)
        if release is not None:
            comparisons["installed_vs_published"] = compare(file_index(release), installed)
        if not report["installed"]["folder_matches"]:
            advice.append("The supplied installation folder name differs from the skill name.")
        if (comparisons["installed_vs_folder"]["status"] != "match" and
                comparisons["installed_vs_package"]["status"] != "match"):
            advice.append("Installed files differ from the current skill folder. Preserve local edits before upgrading.")


def release_manifest(report, version, slug):
    return dict(schema=1, name=report["name"], version=version, repository=slug,
                entry=report["entries"][0], license=report["license"], files=report["files"],
                notices=sorted(k for k in report["files"] if NOTICES.fullmatch(k)),
                package_bytes=report["package_bytes"], asset=report["asset"],
                zip_bytes=report["verified_zip"]["bytes"], sha256=report["verified_zip"]["sha256"])


def validate_manifest(path, report, slug, expected_version):
    if not path.is_file() or path.stat().st_size > 4 << 20:
        raise ValueError("Expected a manifest up to 4 MiB.")
    def unique_object(pairs):
        obj = dict(pairs)
        if len(obj) != len(pairs):
            raise ValueError("Duplicate manifest key.")
        return obj
    supplied = json.loads(path.read_bytes(), object_pairs_hook=unique_object)
    if not isinstance(supplied, dict):
        raise ValueError("Expected a manifest object.")
    version = expected_version.removeprefix("v") if expected_version else report["latest_changelog"]
    expected = release_manifest(report, version, slug or report["repository"])
    if not version:
        report["blockers"].append("No version in CHANGELOG.md. Pass --expect-version from an independent release record.")
        return
    # JSON booleans and integers, or floats and integers, must remain distinct.
    different = sorted(k for k in expected if k not in supplied or
                       json.dumps(supplied[k], sort_keys=True) != json.dumps(expected[k], sort_keys=True))
    if set(supplied) - set(expected):
        different.append("unexpected fields")
    if different:
        hint = " Check --repo, --asset and --expect-version." if {"repository", "version", "asset"} & set(different) else ""
        report["blockers"].append("Manifest mismatch in " + ", ".join(different) + "." + hint)
    else:
        report["manifest_verified"] = True


def inspect_standard(report, readme, text, fields, slug, base, files, repo):
    advice = report["recommendations"]
    name = report["name"]
    header = text.partition("\n---")[0]
    license_id = fields.get("license", "").strip()
    if not license_id or license_id.lower() in ("null", "~"):
        advice.append("Add the applicable license to SKILL.md frontmatter as well as shipping the notice.")
        license_id = None
    elif PRIVATE.search(license_id.encode()):
        license_id = "[redacted]"
    report["license"] = license_id
    documented = sorted({m.rstrip(".") for m in re.findall(
        r"npx skills add (?:https://github\.com/)?([\w-]+/[\w.-]+)", readme)})
    # Also check the repository of non-ZIP downloads such as checksum files.
    links = re.findall(r"github\.com/([\w-]+/[\w.-]+)/releases/latest/download/", readme, re.I)
    ambiguous = len({d.lower() for d in documented + links}) > 1
    if ambiguous:
        report["repository_conflict"] = True
    canonical = slug or ((documented or links)[0] if (documented or links) and not ambiguous else None)
    report["repository"] = canonical
    report["install_commands"] = documented
    if canonical:
        short = canonical.split("/")[-1]
        if short not in (name, name + "-skill"):
            advice.append("Confirm the repository and skill mapping. The names do not follow the usual convention.")
        if any(doc.lower() != canonical.lower() for doc in documented):
            report["repository_conflict"] = True
            advice.append("Reconcile README install commands with the selected repository.")
        if report["asset"] not in (name + ".zip", short + ".zip"):
            advice.append("Check the custom ZIP filename against the repository name and install instructions.")
        if any(x.lower() != canonical.lower() for x in links):
            report["repository_conflict"] = True
            advice.append("The README download link points at a different repository.")
    if name.endswith("-skill"):
        advice.append("For a new skill consider a shorter invocation without -skill. Preserve existing public names.")
    if re.search(r"[\u0400-\u04ff]", header):
        advice.append("Review Cyrillic text in the header against the English repository convention and intended triggers.")
    for key, pattern in (("global install", r"--global\b|skills add [^\n]* -g\b"),
                         ("upgrade instructions", r"\b(?:upgrad\w*|migrat\w*)\b"),
                         ("ZIP build instructions", r"git archive |publish\.py prepare |zip -r "),
                         ("measurement procedure", r"bench/|BENCHMARKS\.md|test_publish\.py|reproduce the")):
        found = bool(re.search(pattern, readme, re.I))
        report["readme_signals"][key] = found
        if not found:
            advice.append(f"Review README coverage of {key}.")
    runners = {os_tag.split("-")[0] for hints in report["workflow_signals"].values()
               for os_tag in hints["runner_mentions"]}
    if runners and not {"ubuntu", "macos", "windows"} <= runners:
        advice.append("Review CI coverage outside the documented runner matrix.")
    tests = [repo / f for f in report["test_files"] if files[f] < 1024**2]
    report["standalone_test_signal"] = any(
        re.search(rb"extractall\(|copytree\(|cpSync\(|skills add ", p.read_bytes()) for p in tests)
    if not report["standalone_test_signal"]:
        advice.append("Check for a standalone installation test outside the checkout.")
    if base == PurePosixPath(".") and report["skill_tree_bytes"] > LIMIT:
        report["blockers"].append("Root installation exceeds the 64 MiB comparison limit.")
    if not report["blockers"]:
        # Root skills can expose repository files to directory installers.
        report["folder_index"] = folder_index(repo / base) if base != PurePosixPath(".") else {
            path: dict(bytes=size, sha256=digest((repo / path).read_bytes()))
            for path, size in files.items() if size is not None and size <= LIMIT}
        report["comparisons"]["folder_vs_package"] = compare(report["files"], report["folder_index"])


def run_tool(command, cwd, env):
    return subprocess.run(command, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                          capture_output=True, timeout=60, encoding="utf-8", errors="replace")


def tool_checks(args, repo, report):
    if not (args.gh or args.check_install or args.skills_cli or args.npx):
        return
    with tempfile.TemporaryDirectory(prefix="skill publisher ") as tmp:
        root = Path(tmp)
        home = root / "home"
        home.mkdir()
        env = {k: v for k, v in os.environ.items() if k.upper() in
               {"PATH", "SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT", "LANG", "LC_ALL"}}
        env.update({k: str(home) for k in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA",
                                           "XDG_CONFIG_HOME", "CODEX_HOME", "GH_CONFIG_DIR", "TEMP", "TMP", "TMPDIR")})
        env.update(DISABLE_TELEMETRY="1", DO_NOT_TRACK="1", GH_NO_UPDATE_NOTIFIER="1",
                   GH_PROMPT_DISABLED="1", NO_COLOR="1", CI="1", NPM_CONFIG_OFFLINE="true",
                   GIT_SSH_COMMAND="false", GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
                   GIT_TERMINAL_PROMPT="0", NPM_CONFIG_GLOBALCONFIG=str(home / "global-npmrc"))
        name = report["name"]
        if args.public_install:
            report["checks"]["public"]["status"] = "unavailable"
        if args.gh:
            result = report["checks"]["gh"] = {"status": "unavailable"}
            try:
                gh = shutil.which("gh")
                if not gh:
                    raise FileNotFoundError()
                result["version"] = run_tool([gh, "--version"], root, env).stdout.splitlines()[0]
                # Keep gh away from remotes, auth, hooks and repository configuration.
                stage = root / "snapshot"
                entry = PurePosixPath(report["entries"][0])
                target = stage / entry.parent if entry.parent != PurePosixPath(".") else stage / name
                target.mkdir(parents=True)
                shutil.copyfile(repo / entry, target / "SKILL.md")
                parent = target.parent
                cmd = [gh, "skill", "publish", "--dry-run", str(parent)]
                done = run_tool(cmd, root, env)
                logs = (done.stdout + "\n" + done.stderr).strip().replace(str(root), "<temp>")
                result.update(status="passed" if done.returncode == 0 else "failed",
                              directory=str(entry.parent.parent), exit_code=done.returncode,
                              warnings=[line for line in logs.splitlines() if "warning" in line.lower()
                                        and "not a git repository" not in line.lower()][:12])
                if done.returncode:
                    report["blockers"].append("GitHub CLI rejected the staged skill metadata.")
            except (OSError, subprocess.TimeoutExpired, IndexError):
                report["recommendations"].append("GitHub CLI dry run unavailable. Check gh and retry.")
        if not (args.check_install or args.skills_cli or args.npx):
            return
        results = report["checks"]["skills"] = {"status": "unavailable", "clients": {}}
        try:
            binary = str(args.skills_cli.resolve(strict=True)) if args.skills_cli else shutil.which("skills")
            if args.npx:
                env.update(NPM_CONFIG_OFFLINE="false", NPM_CONFIG_CACHE=str(home / "npm-cache"),
                           NPM_CONFIG_UPDATE_NOTIFIER="false", NPM_CONFIG_FETCH_RETRIES="1")
                command = [shutil.which("npx") or "npx", "--yes", "--ignore-scripts", "skills@" + SKILLS_VERSION]
                results["launcher"] = "npx skills@" + SKILLS_VERSION
            elif not binary:
                raise FileNotFoundError()
            elif binary.endswith((".js", ".mjs", ".cjs")):
                command = ["node", binary]
            else:
                command = [binary]
            version = run_tool(command + ["--version"], root, env)
            if version.returncode or not version.stdout.strip():
                raise ValueError()
            results["version"] = version.stdout.strip().splitlines()[0][:80]
            if args.npx and results["version"] != SKILLS_VERSION:
                raise ValueError()
            for agent, client in (("codex", "Codex"), ("claude-code", "Claude Code"),
                                  ("antigravity", "Antigravity")):
                if agent not in report["targets"]:
                    continue
                project = root / ("empty " + agent)
                project.mkdir()
                run = run_tool(command + ["add", str(repo), "-a", agent, "--copy", "-y", "--no-config", "--no-telemetry"], project, env)
                path = CLIENTS[client] + name
                item = results["clients"][client] = dict(path=path, exit_code=run.returncode, status="failed")
                folder = project / path
                try:
                    if run.returncode or folder.is_symlink() or not folder.resolve().is_relative_to(project.resolve()):
                        raise ValueError()
                    actual = folder_index(folder)
                    delta = compare(report["folder_index"], actual)
                    item.update(delta, files=len(actual), bytes=sum(f["bytes"] for f in actual.values()))
                except (OSError, ValueError):
                    pass
            results["status"] = ("passed" if all(i["status"] == "match" for i in results["clients"].values())
                                 else "failed")
            if results["status"] == "failed":
                report["blockers"].append("Skills CLI placement failed or copied unexpected files.")
            if args.public_install:
                public_install(command, env, root, repo, report)
        except (OSError, ValueError, subprocess.TimeoutExpired):
            report["recommendations"].append("Installation check unavailable. Supply a local Skills CLI with --skills-cli.")


def release_policy(args, repo, report):
    """Evaluate the publication profile separately from minimum package validity."""
    issues = report["strict_issues"]
    checks = report["checks"]
    comparisons = report["comparisons"]
    version = report.get("candidate_version")
    if args.gate:
        version = report.get("expected_version")
        if not args.check_account and args.expect_login:
            report["preflight"]["account"] = gate.outcome(
                "UNKNOWN", "Personal release policy needs --check-account to verify GitHub CLI.")
    tag = report.get("tag", {})
    if report.get("name"):
        if not report["has_readme"]:
            issues.append("Supply a nonempty README.md.")
        if not report["latest_changelog"] or not report["has_release_notes"]:
            issues.append("Add a versioned CHANGELOG.md entry with release notes.")
        if version and version != report["latest_changelog"]:
            issues.append("Match the candidate version to the newest changelog entry.")
        if not report["test_files"] and (report["has_scripts"] or not report["scenario_files"]):
            issues.append("Include tests in tests/, test/ or qa/. Instructions may use evals/ scenarios.")
        if report["workflows"] and not any(w["jobs"] for w in report["workflow_signals"].values()):
            issues.append("No jobs detected in the supplied workflows.")
        if not version and report.get("expected_version") and report["latest_changelog"] != report["expected_version"]:
            issues.append("Match the expected version to the newest changelog entry.")
        if report.get("inventory", {}).get("git_status") == "unavailable":
            issues.append("Git inventory unavailable for this checkout.")
        if report["readme_placeholders"]:
            issues.append("Replace README placeholders before publication.")
        if report.get("repository_conflict"):
            issues.append("Correct conflicting repository or asset names in README links and commands.")
    for label, requested in (("gh", args.gh), ("skills", args.npx or args.check_install or args.skills_cli),
                             ("public", args.public_install)):
        status = checks[label]["status"]
        if label == "public" and status == "different":
            continue  # Unreleased local changes can differ from the GitHub default branch.
        if requested and status != "passed":
            issues.append(f"Requested {label} check did not pass ({status}).")
    if (args.tag or args.latest) and "commit" not in tag:
        issues.append("Confirm the requested release tag against local Git history.")
    if comparisons.get("published_vs_tag", {}).get("status") == "different":
        issues.append("The published ZIP does not match its tag.")
    if args.require_installed_match and report.get("installed") and (not report["installed"]["folder_matches"] or all(
            comparisons[k]["status"] != "match" for k in ("installed_vs_folder", "installed_vs_package"))):
        report["blockers"].append("The installation name or contents differ from both supported installation layouts.")
    for key in ("identity", "account"):
        result = report["preflight"][key]
        if result["status"] == "FAIL":
            report["blockers"].append(result["detail"])
        elif result["status"] == "UNKNOWN" and not args.gate:
            issues.append(result["detail"])
    if version:
        existing = set()
        rebuild = args.rebuild or (args.gate and tag.get("name", "").removeprefix("v") == version)
        if (repo / ".git").exists():
            try:
                names = git_output(repo, "for-each-ref", "--format=%(refname:strip=2)", "refs/tags/").decode().splitlines()
                versions = [tag_name.removeprefix("v") for tag_name in names if valid_version(tag_name.removeprefix("v"))]
                report["highest_local_version"] = max(versions, key=version_key, default=None)
                if versions and not rebuild and version_key(version) <= version_key(report["highest_local_version"]):
                    issues.append("Candidate version must exceed the highest local version tag.")
                existing.update(n for n in names if valid_version(n.removeprefix("v"))
                                and version_key(n.removeprefix("v")) == version_key(version))
            except (OSError, ValueError, subprocess.TimeoutExpired):
                issues.append("Could not check for a local tag with the candidate version.")
        if tag.get("name", "").removeprefix("v") == version:
            existing.add(tag["name"])
        report["existing_version_tags"] = sorted(existing)
        if rebuild:
            if args.gate and tag.get("commit") != report["preflight"]["source"]["head"]:
                report["blockers"].append("The candidate tag must identify the reviewed commit.")
            if (existing != {tag.get("name")} or comparisons.get("package_vs_tag", {}).get("status") != "match"
                    or comparisons.get("published_vs_tag", {}).get("status", "match") != "match"):
                report["blockers"].append("A rebuild requires one matching version tag and identical install files.")
        elif existing:
            issues.append("Version already tagged. Bump it or verify an identical build with --rebuild and its tag.")
    report["strict_issues"] = list(dict.fromkeys(issues))
    report["strict"] = args.strict
    report["package_errors"] = list(report["blockers"])
    report["package_status"] = "FAIL" if report["package_errors"] else "PASS"
    pair = report["readme_pair"]
    pair["required"] = args.require_bilingual
    if args.require_bilingual:
        for issue in pair["issues"]:
            if issue not in report["strict_issues"]:
                report["strict_issues"].append(issue)
            if issue not in report["blockers"]:
                report["blockers"].append(issue)
    elif pair["issues"]:
        if pair["files"]["README.md"]["switch"] or pair["files"]["README.ru.md"]["present"]:
            report["recommendations"].extend(pair["issues"])
        else:
            report["recommendations"].append("For a new skill, use both README templates and --require-bilingual.")
    report["policy_issues"] = list(report["strict_issues"])
    if args.strict:
        report["blockers"].extend(issue for issue in report["strict_issues"] if issue not in report["blockers"])
    report["recommendations"] = [item for item in dict.fromkeys(report["recommendations"])
                                 if item not in report["strict_issues"]]



def evidence_lines(r):
    lines = []
    if "name" in r:
        lines += ["", "## Distribution", f"- Skill · `{r['name']}`",
                  f"- Repository · {r['repository'] or 'unspecified'}",
                  f"- Header license · {r['license'] or 'not declared'}",
                  f"- Candidate version · {r['candidate_version'] or r['expected_version'] or 'not supplied'}",
                  f"- Standalone test signal · {r['standalone_test_signal']}"]
    if r.get("highest_local_version"):
        lines.append("- Highest local version tag · " + r["highest_local_version"])
    if r.get("existing_version_tags"):
        lines.append("- Same-version tags · " + ", ".join(r["existing_version_tags"]))
    if "published" in r:
        p = r["published"]
        lines += [f"- {p['source']} · `{p['asset']}` · {p['bytes']} bytes · {p['files']} files · "
                  f"{p['unpacked_bytes']} bytes unpacked", f"- Release SHA-256 · `{p['sha256']}`", f"- GitHub digest · {'verified' if p['digest_verified'] else 'not checked'}"]
    if "tag" in r:
        t = r["tag"]
        lines.append(f"- Local tag · `{t['name']}` · {t.get('commit', 'unverified')}")
    if "installed" in r:
        i = r["installed"]
        lines.append(f"- Existing install · {i['files']} files · {i['bytes']} bytes")
    if r["comparisons"]:
        lines += ["", "## File comparisons", "Missing and extra refer to the first set relative to the second.",
                  "", "| Observed vs reference | Result | Identical | Missing | Extra | Changed |",
                  "|---|---|---:|---:|---:|---:|"]
        for label, d in r["comparisons"].items():
            lines.append(f"| {label.replace('_', ' ')} | {d['status']} | {d['matched_files']} | "
                         f"{len(d['missing'])} | {len(d['extra'])} | {len(d['changed'])} |")
        lines.append("")
        for label, d in r["comparisons"].items():
            for field in ("missing", "changed", "extra"):
                if d[field]:
                    paths = ", ".join(f"`{p}`" for p in d[field])
                    lines.append(f"- {label.replace('_', ' ')} · {field} · {paths}")
    if r.get("manifest_verified"):
        lines.append("\nManifest verified against the local package and supplied ZIP.")
    lines += ["", "## Optional checks"]
    for label, item in r["checks"].items():
        lines.append(f"- {label} · {item['status']} · {item.get('version', 'no version recorded')}")
        if label == "public":
            lines.extend(public_lines(r))
        if label == "gh" and "directory" in item:
            lines.append(f"  - Metadata dry run in a temporary copy of `{item['directory']}`")
            lines.extend("  - " + line.replace("\t", " ") for line in item["warnings"])
        for client, check in item.get("clients", {}).items():
            lines.append(f"  - {client} · `{check['path']}` · {check['status']} · {check.get('files', 0)} files")
    return lines


def markdown(r):
    def bullets(items):
        return [f"- {v}" for v in items] or ["- None detected."]
    mode = "strict" if r["strict"] else "standard"
    verdict = "blocked" if r["blockers"] else "passed"
    lines = ["# Local skill audit", "", f"Skill Publisher {r['publisher_version']} · {mode} package · **{verdict}**",
             ""]
    lines += ["", "## Package checks · " + r["package_status"], *bullets(r["package_errors"]),
              "", "## Publisher policy", *bullets(r["policy_issues"])]
    pair = r["readme_pair"]
    mode = "required" if pair["required"] else "advisory"
    lines += ["", f"## Bilingual README structure · {pair['status']} ({mode})"]
    for name, counts in pair["files"].items():
        lines.append(f"- {name} · {counts['prompts']} prompts · {counts['conversations']} conversations")
    resources = r.get("resource_checks", {})
    if resources.get("dependencies") or resources.get("privacy_review"):
        lines += ["", "## Script resources and privacy review"]
    for path, targets in resources.get("dependencies", {}).items():
        lines.append(f"- Script {path} reads or names " + ", ".join(targets))
    for signal in resources.get("privacy_review", []):
        lines.append(f"- Review output from {signal['file']} at line {signal['line']}. Possible preview or diff.")
    lines.extend(gate.lines(r))
    lines += ["", "## Recommendations", *bullets(r["recommendations"]), "", "## Observed files",
             *bullets(r["entries"] + r["test_files"] + r["scenario_files"] + [w for w in r["workflows"] if w not in r["workflow_signals"]])]
    for path, hints in r["workflow_signals"].items():
        lines.append(f"- {path} · runner mentions {', '.join(hints['runner_mentions']) or 'unknown'}"
                     f" · test command signal {hints['test_command']}")
    if "files" in r:
        lines.extend(["", f"Skill tree · {r['skill_tree_files']} files · {r['skill_tree_bytes']} bytes",
                      f"\nPlanned package `{r['asset']}` · {len(r['files'])} files · {r['package_bytes']} bytes",
                      "", "| File | Bytes |", "|---|---:|"])
        lines.extend(f"| `{k}` | {v['bytes']} |" for k,v in r["files"].items())
        requirements = [re.sub(r"!?\[([^]]*)\]\([^)]+\)", r"\1", line) for line in r["requirements_lines"]]
        lines.extend(["", f"Instruction lines · {r['instruction_lines']}",
                      f"\nLatest changelog heading · {r['latest_changelog'] or 'absent'}",
                      "", "## Documentation signals and runtime hints",
                      *bullets(requirements + r["manifests"] + r["runtime_hints"])])
        if r["import_hints"]:
            lines.append("- Import hints · " + ", ".join(r["import_hints"]))
        for key in ("client_rows", "readme_signals"):
            lines.extend(f"- {k} · {'found' if v else 'not detected'}" for k,v in r[key].items())
    lines.extend(inventory_lines(r))
    lines.extend(evidence_lines(r))
    if "verified_zip" in r:
        z = r["verified_zip"]
        lines += ["", "## ZIP matched local files", f"{z['matched_files']} files · {z['bytes']} bytes",
                  "", f"SHA-256 `{z['sha256']}`"]
    if "canonical_zip" in r:
        expected = r["canonical_zip"]
        lines += ["", "## Publisher build", f"Byte comparison · {expected['status']}",
                  "", f"Expected SHA-256 `{expected['sha256']}`"]
    lines += ["", "## Limits",
              "Static signals cannot establish task success or hosted CI results. External evidence depends "
              "on the selected reviewer or job. Verify provenance and rights separately. Publication requires owner approval."]
    return "\n".join(lines) + "\n"


def save(out, report, raw, slug):
    name = report["name"]
    version = report["candidate_version"]
    asset = report["asset"]
    checksum = report["verified_zip"]["sha256"]
    notes = report["changes"] or "No matching changelog text. Write and verify the changes before posting."
    source = f"https://github.com/{slug}" if slug else "Confirm the owner and repository name."
    install = f"`npx skills add {slug}`" if slug else "Confirm the install command."
    labels = {"codex": "Codex", "claude-code": "Claude Code", "antigravity": "Antigravity"}
    paths = "\n".join(f"- {labels[key]} · `{CLIENTS[labels[key]]}`" for key in report["targets"])
    if "folder" not in report["channels"]:
        install = f"Extract `{asset}` into the selected project skills directory."
    release = f"""# {name} v{version} · local draft

{notes}

## Installation

Extract `{asset}` into the project skills directory. Keep the `{name}` folder intact.

{paths}

SHA-256 `{checksum}`

Before posting, confirm the tag, resolve relative links and add verified test results and limitations.
"""
    listing = f"""# Directory and GitHub metadata · draft

**Name** · {name}

{report['description']}

**Proposed source** · {source}

**Entry** · `{report['entries'][0]}`

**Install after publication** · {install}

**Suggested topics** · agent-skills, {name}

## Owner review

- Confirm the summary, licensing, supported clients and data handling.
- Replace provisional links with verified public URLs. Check the release asset and install from scratch.
- Check directory rules, search for duplicates and obtain separate approval for each submission.
"""
    manifest = release_manifest(report, version, report["repository"])
    artifacts = {"evidence-template.json": json.dumps(gate.template(report), indent=2) + "\n",
                 "MANIFEST.json": json.dumps(manifest, indent=2, sort_keys=True) + "\n", asset: raw, "SHA256SUMS": f"{checksum}  {asset}\n",
                 "audit.json": json.dumps(report, indent=2, ensure_ascii=False)+"\n",
                 "audit.md": markdown(report), "release-notes.md": release, "listing.md": listing}
    out.mkdir(parents=True, exist_ok=False)
    for path, data in artifacts.items():
        with (out / path).open("xb") as f:
            f.write(data if isinstance(data, bytes) else data.encode("utf-8"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version="Skill Publisher " + VERSION)
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("audit", help="Read a local repository and optionally compare an install ZIP")
    prepare = commands.add_parser("prepare", help="Write a new local release directory")
    run = commands.add_parser("probe", help="Execute one explicitly trusted packaged Python script")
    run.add_argument("repository", type=Path)
    run.add_argument("--zip", type=Path, required=True)
    run.add_argument("--sha256", required=True)
    run.add_argument("--script", required=True)
    run.add_argument("--arg", action="append", default=[])
    run.add_argument("--expect", required=True)
    run.add_argument("--json", action="store_true")
    for cmd in (check, prepare):
        cmd.add_argument("repository", type=Path)
        cmd.add_argument("--json", action="store_true", help="Print JSON instead of Markdown")
        cmd.add_argument("--strict", action="store_true", help="Enforce static package conventions and requested checks")
        cmd.add_argument("--require-bilingual", action="store_true",
                         help="Require English and Russian README templates, switches, prompts and conversations")
        cmd.add_argument("--client", choices=gate.CLIENTS, action="append", help="Release scope, repeat to select clients. Default all")
        cmd.add_argument("--zip-only", action="store_true", help="Limit the release scope to the ZIP channel")
        cmd.add_argument("--verify-cli-version", action="store_true", help="Require installed CLI version evidence")
        cmd.add_argument("--require-installed-match", action="store_true", help="Require --installed to match one expected layout")
        cmd.add_argument("--expect-login", help="Check HEAD and prospective Git noreply identities for this personal login")
        cmd.add_argument("--check-account", action="store_true", help="Contact GitHub via gh to check --expect-login")
        cmd.add_argument("--public-install", action="store_true", help="Test GitHub tag and default branch with the selected installer")
        cmd.add_argument("--installed", type=Path, help="Compare an existing skill folder without modifying it")
        cmd.add_argument("--repo", help="Owner/repository for checks and drafts")
        cmd.add_argument("--asset", help="Expected ZIP filename, independent of the skill name")
        source = cmd.add_mutually_exclusive_group()
        source.add_argument("--published-zip", type=Path, help="Compare a prior release, allowing differences")
        source.add_argument("--latest", action="store_true", help="Fetch the public GitHub release for --repo")
        cmd.add_argument("--tag", help="Compare against this exact local Git tag")
        cmd.add_argument("--gh", action="store_true", help="Run gh skill publish --dry-run on staged metadata")
        installer = cmd.add_mutually_exclusive_group()
        installer.add_argument("--npx", action="store_true", help=f"Allow npx to fetch Skills CLI {SKILLS_VERSION} in a temporary home for installation tests")
        installer.add_argument("--check-install", action="store_true", help="Run Skills CLI in fresh projects for the selected clients")
        installer.add_argument("--skills-cli", type=Path, help="Run installation tests with a trusted local CLI or .mjs")
    check.add_argument("--ci-run", help="Read one GitHub Actions run for --gate with gh (20 seconds total)")
    check.add_argument("--require-job", action="append", default=[], help="Exact required CI job name. Repeat for the matrix.")
    check.add_argument("--gate", action="store_true", help="Require strict packaging and observed release checks. Unknown exits 3")
    check.add_argument("--evidence", type=Path, help="External JSON observations for --gate")
    check.add_argument("--evidence-sha256", help="Evidence digest supplied independently by a trusted reviewer or job")
    check.add_argument("--require-canonical", action="store_true",
                       help="Require --zip to match a fresh Publisher build byte for byte. Implied by --gate.")
    check.add_argument("--manifest", type=Path, help="Verify MANIFEST.json with --zip")
    check.add_argument("--expect-version", help="Expected version for manifest verification")
    check.add_argument("--zip", type=Path, help="Compare against local package files without extracting")
    prepare.add_argument("--version", required=True, help="Candidate version such as 0.1.0")
    prepare.add_argument("--rebuild", action="store_true", help="Require the same version tag and matching package contents")
    prepare.add_argument("--out", type=Path, required=True, help="New directory outside the repository")
    parser.set_defaults(gate=False, rebuild=False, expect_version=None, evidence=None, evidence_sha256=None)
    args = parser.parse_args()
    if args.command == "probe":
        result = {"status": "FAIL"}
        try:
            repo = args.repository.resolve(strict=True)
            report, payload = audit(repo)
            raw = read_zip(args.zip)
            if report["blockers"] or digest(raw) != args.sha256:
                raise ValueError()
            observed = archive_files(raw, report["name"])
            if observed != payload:
                raise ValueError()
            probe(observed, args.script, args.arg, json.loads(args.expect))
            result.update(status="PASS", sha256=args.sha256)
        except ZIP_ERRORS + (subprocess.SubprocessError, RecursionError):
            result.update(detail="Verify package, digest, script, timeout and expected JSON fields.")
        print(json.dumps(result) if args.json else result["status"])
        return int(result["status"] != "PASS")
    if args.command == "audit" and args.require_canonical and not args.zip:
        parser.error("--require-canonical requires --zip.")
    args.strict = args.strict or args.gate
    if getattr(args, "ci_run", None) is not None:
        if (not args.gate or not args.repo or not re.fullmatch(r"[1-9][0-9]{0,19}", args.ci_run)
                or not re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9_.-]+", args.repo)
                or args.repo.split("/")[1] in (".", "..")):
            parser.error("--ci-run needs a numeric run ID, --gate and --repo owner/name.")
        if not args.require_job or len(set(args.require_job)) != len(args.require_job) or any(not k.strip() for k in args.require_job):
            parser.error("Specify the expected matrix with --require-job for each required job.")
    elif getattr(args, "require_job", None):
        parser.error("--require-job requires --ci-run.")
    if args.require_installed_match and not args.installed:
        parser.error("--require-installed-match needs --installed.")
    if args.check_account and not args.expect_login:
        parser.error("--check-account needs --expect-login.")
    if args.expect_login is not None and not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,38}(?:\[bot\])?", args.expect_login):
        parser.error("Expected a GitHub login.")
    if args.evidence and not args.gate:
        parser.error("--evidence requires --gate.")
    if args.evidence_sha256 is not None and (not args.evidence or not re.fullmatch(r"[a-fA-F0-9]{64}", args.evidence_sha256)):
        parser.error("Provide --evidence and a 64-digit SHA-256 digest.")
    repo = args.repository.resolve(strict=True)
    if not repo.is_dir():
        parser.error("Expected a repository directory.")
    version = None
    if args.command == "prepare":
        version = args.version.removeprefix("v")
        if not valid_version(version):
            parser.error("Expected x.y.z with optional prerelease and build suffixes.")
        out = args.out.resolve()
        if args.installed and out.is_relative_to(args.installed.resolve()):
            parser.error("Output must be outside the existing installation.")
        if (out.is_relative_to(repo) or out.exists() or args.out.is_symlink()
                or any(parent.exists() and parent.samefile(repo) for parent in out.parents)):
            parser.error("Use a new output directory outside the source.")
    if args.repo is not None and not re.fullmatch(r"[a-zA-Z0-9][\w-]*/[\w-][\w.-]*", args.repo, re.ASCII):
        parser.error("Expected owner/repository.")
    if args.asset is not None and not safe_asset(args.asset):
        parser.error("Expected a portable ZIP filename without a directory.")
    if args.tag and (not re.fullmatch(r"\w[\w.+-]{0,119}", args.tag, re.ASCII) or ".." in args.tag):
        parser.error("Expected an exact local tag name.")
    if args.latest and (not args.repo or args.tag):
        parser.error("--latest needs --repo and obtains the tag directly from GitHub.")
    if args.public_install and not (args.repo and (args.tag or args.latest) and
                                    (args.skills_cli or args.npx or args.check_install)):
        parser.error("--public-install needs --repo, --tag or --latest and one installer option.")
    if version and args.rebuild and not (args.tag or args.latest):
        parser.error("--rebuild requires --tag or --latest.")
    if not version and args.expect_version is not None and not valid_version(args.expect_version.removeprefix("v")):
        parser.error("Invalid expected version.")
    if not version and ((args.manifest and not args.zip) or (args.expect_version and not args.manifest and not args.gate)):
        parser.error("--manifest requires --zip. Outside --gate, --expect-version requires --manifest.")
    report, payload = audit(repo, version, args.asset, args.repo)
    report["operation"] = args.command
    report["targets"] = [key for key in gate.CLIENTS if not args.client or key in args.client]
    report["channels"] = ["zip"] if args.zip_only else ["folder", "zip"]
    report["expected_version"] = args.expect_version.removeprefix("v") if args.expect_version else None
    report["version_command"] = args.verify_cli_version or report.get("version_command", False)
    if not report["blockers"]:
        try:
            compare_states(args, repo, report, payload)
        except ZIP_ERRORS + (KeyError, TypeError) as error:
            report["blockers"].append(f"Could not complete the requested comparison ({error}).")
        if not report["blockers"]:
            tool_checks(args, repo, report)
    if not report["blockers"]:
        if version:
            raw = build(report["name"], payload)
            verify(raw, report, payload)
        elif args.zip:
            try:
                raw = read_zip(args.zip)
                verify(raw, report, payload)
                if (args.require_canonical or args.gate) and not report["blockers"]:
                    expected = build(report["name"], payload)
                    matches = raw == expected
                    report["canonical_zip"] = dict(status="match" if matches else "different",
                                                   sha256=digest(expected))
                    if not matches:
                        report["blockers"].append(
                            "ZIP bytes differ from the Publisher build. Rebuild the candidate with prepare.")
                if args.zip.name != report["asset"]:
                    report["strict_issues"].append("The candidate ZIP filename differs from the planned asset.")
                if args.manifest and args.strict and args.zip.name != report["asset"]:
                    report["manifest_verified"] = False
                elif args.manifest and not report["blockers"]:
                    validate_manifest(args.manifest, report, args.repo, args.expect_version)
            except (OSError, ValueError, RecursionError) as exc:
                report["blockers"].append(f"Cannot verify candidate ZIP or manifest ({exc}).")
    report["preflight"] = preflight(repo, args.repo, args.expect_login, args.check_account)
    release_policy(args, repo, report)
    gate.evaluate(repo, args, report, inspect_run)
    if version and not report["blockers"]:
        save(out, report, raw, report["repository"])
    print(json.dumps(report, indent=2) if args.json else markdown(report), end="\n")
    if args.gate:
        return {"PASS": 0, "FAIL": 1, "UNKNOWN": 3}[report["gate"]["status"]]
    return int(bool(report["blockers"]))


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        sys.exit(main())
    except (OSError, ValueError, RuntimeError) as error:
        print(f"Cannot complete request ({error}).", file=sys.stderr)
        sys.exit(2)
