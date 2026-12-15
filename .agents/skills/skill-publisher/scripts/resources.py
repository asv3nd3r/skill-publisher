"""Check literal resource paths against package bytes, without opening targets."""
import posixpath
import re
from pathlib import PurePosixPath
from urllib.parse import unquote


_BUNDLED = ("scripts/", "references/", "assets/")
_CLAUDE = re.compile(r"\$(?:\{CLAUDE_SKILL_DIR\}|CLAUDE_SKILL_DIR)/")
_MARKUP = re.compile(
    r"(?P<code>`[^`]*`)|"
    r"(?:!?\[[^\[\]]*\]\(|^ {0,3}\[[^\[\]]+\]:\s*)(?P<link><[^>]+>|[^)\s]+)"
)
_WORD = re.compile(
    rf"""(?<![\w/.$%+-])(?:(["'`])([^"'`]+)\1|((?:{_CLAUDE.pattern})?[\w./%+-]+))"""
)
_ICON = re.compile(r"""^[ \t]*icon_(?:small|large):[ \t]*(?:"([^"]+)"|'([^']+)'|([^\s#]+))""", re.M)


def _literals(text):
    for match in _WORD.finditer(text):
        quoted, word = match[2], match[3]
        if quoted and (" " in quoted.partition("/")[0] or re.search(r"\.\w+\s", quoted)):
            # A code span may hold a command with arguments instead of a filename.
            yield from _literals(quoted)
            continue
        path = (quoted or word).rstrip(".")
        if posixpath.splitext(path)[1] or _CLAUDE.match(path):
            yield "instruction dependency", path


def _markdown(text):
    """Keep commands inside code, but ignore literal examples of Markdown links."""
    fence = ""
    for line in text.replace("\\", "/").splitlines():
        marker = re.match(r"^ {0,3}(`{3,}|~{3,})", line)
        if marker:
            if not fence:
                fence = marker[1]
            elif marker[1].startswith(fence) and not line[marker.end():].strip():
                fence = ""
            continue
        offset = 0
        for match in _MARKUP.finditer(line):
            yield from _literals(line[offset:match.start()])
            offset = match.end()
            if match["code"]:
                if "](" not in match["code"] and "]:" not in match["code"]:
                    yield from _literals(match["code"])
            elif not fence:
                yield "install link", match["link"].strip("<>")
        yield from _literals(line[offset:])


def _targets(payload):
    for source, data in payload.items():
        if source == "agents/openai.yaml":
            for icon in _ICON.finditer(data.decode("utf-8-sig")):
                yield source, "icon", next(value for value in icon.groups() if value)
        elif source.endswith(".md") and not source.startswith("assets/"):
            for kind, target in _markdown(data.decode("utf-8-sig")):
                yield source, kind, target


def inspect_resources(payload, repo_files, base, errors, advice):
    """Resolve document links locally and skill commands from the install root."""
    folders = {str(p) for name in payload for p in PurePosixPath(name).parents}
    seen = set()
    for source, kind, target in _targets(payload):
        if kind == "install link" and re.match(r"(?:https?://|ftp://|mailto:|//)", target, re.I):
            continue
        path = unquote(re.split(r"[?#]", target, maxsplit=1)[0]).replace("\\", "/")
        if not path:
            continue
        literal = kind == "instruction dependency"
        rooted = _CLAUDE.match(path)
        if rooted:
            path = path[rooted.end():]
        path = posixpath.normpath(path)
        bundled = path.startswith(_BUNDLED)
        parent = "" if rooted or kind == "icon" or (literal and bundled) else posixpath.dirname(source)
        dest = posixpath.normpath(posixpath.join(parent, path))
        if dest in payload or (kind != "icon" and dest in folders):
            continue
        dropped = repo_files.get(str(base / dest)) is not None
        if literal and not (rooted or dropped or bundled or (path.startswith("../") and dest.startswith(_BUNDLED))):
            # A reference can discuss files in the user's project, such as OUTPUT.mp4.
            continue
        if (source, dest) in seen:
            continue
        seen.add((source, dest))
        if any(c in dest for c in "$*{}<>"):
            advice.append(f"Verify dynamic {kind} from {source} to {dest}.")
            continue
        detail = " Present in source but excluded from the package." if dropped else ""
        errors.append(f"Unresolved {kind} from {source} to {dest}.{detail}")
