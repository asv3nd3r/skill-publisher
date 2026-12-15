"""Read the portable SKILL.md YAML subset without loading arbitrary YAML objects."""

import json
import re


_FIELDS = {"name", "description", "compatibility", "license", "allowed-tools", "metadata"}
# Reject ambiguous plain scalars across YAML 1.1 and 1.2 readers.
_TYPED = re.compile(
    r"~|null|yes|no|true|false|on|off|[-+]?(?:\.inf|\.nan|0[xbo][0-9a-f_]+|"
    r"(?:\d[\d_]*(?:\.[\d_]*)?|\.[\d_]+)(?:e[-+]?\d+)?|\d+(?::\d+)+)|"
    r"\d{4}-\d\d?-\d\d?(?:[Tt ].*)?", re.I)
_BLOCK = re.compile(r"([|>])([+-]?[1-9]?|[1-9][+-]?)")
# YAML's character set applies even inside comments. The portable profile is
# stricter about control characters in the decoded field values.
_ILLEGAL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x84\x86-\x9f\ud800-\udfff\ufffe\uffff]")
_CONTROL = re.compile(r"[\x00-\x09\x0b-\x1f\x7f-\x9f\ud800-\udfff]")


class _FormatProblem(ValueError):
    """A diagnostic safe to display without echoing untrusted input."""


def _quoted(raw):
    if raw.startswith('"'):
        try:
            return json.JSONDecoder().raw_decode(raw)
        except json.JSONDecodeError as exc:
            if raw[exc.pos:exc.pos + 1] == "\t":
                raise _FormatProblem("unsupported literal tab in a portable string.") from None
            if re.match(r"\\(?:[0ave N_LP]|x[\da-fA-F]{2}|U[\da-fA-F]{8})", raw[exc.pos:]):
                raise _FormatProblem("unsupported YAML escape. Use JSON-style escapes or literal text.") from None
            raise _FormatProblem("malformed YAML double-quoted string.") from None
    match = re.match(r"'(?:[^']|'')*'", raw)
    if not match:
        raise _FormatProblem("malformed YAML single-quoted string.")
    return match[0][1:-1].replace("''", "'"), match.end()


def _plain(raw):
    return re.split(r"(?<!\S)#", raw, maxsplit=1)[0].strip()


def _string(raw):
    if raw.startswith(("'", '"')):
        value, end = _quoted(raw)
        if not re.fullmatch(r"(?:[ \t]+#.*)?", raw[end:].rstrip()):
            raise ValueError
    else:
        value = _plain(raw)
        if value.startswith(("!", "&", "*")):
            raise _FormatProblem("unsupported YAML tag, anchor or alias. Use a literal string.")
        if (not value or re.match(r"^[|>'#%@`\[\]{}]|^[-?:](?:\s|$)", value)
                or re.search(r":(?:\s|$)", value) or _TYPED.fullmatch(value)):
            raise ValueError
    if _CONTROL.search(value):
        raise _FormatProblem("unsupported control character in a portable string.")
    return value


def _pair(line, flow=False):
    if line.startswith(("'", '"')):
        key, end = _quoted(line)
        rest = line[end:].lstrip(" ")
    else:
        delim = re.search(r":(?=\s|$)", line)
        if not delim:
            raise ValueError
        raw = line[:delim.start()].rstrip()
        if _plain(raw) != raw or (flow and re.search(r"[\[\]{},]", raw)):
            raise ValueError
        key, rest = _string(raw), line[delim.start():]
    if not key.strip() or _CONTROL.search(key) or not rest.startswith(":"):
        raise ValueError
    if not flow and len(rest) > 1 and rest[1] not in " \t":
        raise ValueError
    return key, rest[1:].strip()


def _flow_metadata(raw):
    if not raw.startswith("{"):
        raise ValueError
    rest, values = raw[1:].lstrip(), {}
    while not rest.startswith("}"):
        key, rest = _pair(rest, flow=True)
        if rest.startswith(("'", '"')):
            _, end = _quoted(rest)
        else:
            delim = re.search(r"[,}]", rest)
            if not delim or re.search(r"[\[\]{}]|(?<!\S)#", rest[:delim.start()]):
                raise ValueError
            end = delim.start()
        if key in values:
            raise ValueError
        values[key] = _string(rest[:end].strip())
        rest = rest[end:].lstrip()
        if not rest.startswith((",", "}")):
            raise ValueError
        if rest[0] == ",":
            rest = rest[1:].lstrip()
    if not re.fullmatch(r"}(?:[ \t]+#.*)?", rest):
        raise ValueError
    return values


def _fold(lines):
    """Fold wrapped lines and retain paragraph breaks and more-indented text."""
    out, blanks, previous = [], 0, None
    for line in lines:
        if not line:
            blanks += 1
            continue
        if previous is None:
            out.append("\n" * blanks)
        elif previous.startswith(" ") or line.startswith(" "):
            out.append("\n" * (1 + blanks))
        else:
            out.append("\n" * blanks if blanks else " ")
        out.append(line)
        previous, blanks = line, 0
    return "".join(out) + "\n" * blanks


def _scalar(raw, children):
    marker = _BLOCK.fullmatch(_plain(raw))
    if marker:
        style, options = marker.groups()
        indent = next((int(c) for c in options if c.isdigit()), None)
        lines = []
        for i, line in enumerate(children):
            if line.strip() and indent is None:
                indent = len(line) - len(line.lstrip(" "))
                if any(len(blank) > indent for blank in children[:i]):
                    raise _FormatProblem("malformed YAML block. Reduce the indentation of leading blank lines.")
            if indent and line.startswith(" " * indent):
                lines.append(line[indent:])
            elif not line.strip():
                lines.append("")
            elif line.lstrip().startswith("#"):
                if any(map(_plain, children[i+1:])):
                    raise ValueError
                break
            else:
                raise _FormatProblem("malformed YAML block. Check the indentation of its content.")
        value = ("\n".join(lines) if style == "|" else _fold(lines)) + "\n"
        if "+" not in options:
            value = value.rstrip("\n") + ("" if "-" in options else "\n")
        if _CONTROL.search(value):
            raise _FormatProblem("unsupported control character in a portable string.")
        return value
    lines = [raw] + [line.strip() for line in children]
    while lines and not _plain(lines[-1]):
        lines.pop()
    start = next((i for i, line in enumerate(lines) if _plain(line)), None)
    if start is None:
        raise ValueError
    lines = lines[start:]
    if lines[0].startswith('"'):
        if any(line.endswith("\\") for line in lines[:-1]):
            raise _FormatProblem("unsupported YAML line escape. Use a folded block instead.")
        return _string(_fold(lines).replace("\n", "\\n"))
    if not lines[0].startswith("'") and any(_plain(s) != s for s in lines[:-1]):
        raise ValueError
    return _string(_fold(lines))


def _check_line(line, index):
    """Check raw input before comments, whitespace and client extensions are discarded."""
    forbidden = _ILLEGAL.search(line)
    if forbidden:
        raise _FormatProblem(f"line {index + 2}: malformed YAML. Remove U+{ord(forbidden[0]):04X}.")
    if line.lstrip(" ").startswith("\t") and _plain(line):
        raise _FormatProblem(f"line {index + 2}: unsupported tab indentation. Indent with spaces.")


def _entries(lines):
    i = 0
    while i < len(lines):
        start, line = i, lines[i]
        i += 1
        _check_line(line, start)
        if not _plain(line):
            continue
        if line.startswith((" ", "{")):
            raise _FormatProblem("unsupported YAML layout. Use one aligned key per line.")
        key, raw = _pair(line)
        while i < len(lines) and (not lines[i].strip() or lines[i].startswith(" ")):
            _check_line(lines[i], i)
            i += 1
        yield start, key, raw, lines[start+1:i]


def _metadata(raw, children):
    if _plain(raw):
        if any(map(_plain, children)):
            raise ValueError
        return _flow_metadata(raw)
    first = next((s for s in children if _plain(s)), "")
    width = len(first) - len(first.lstrip(" "))
    if not width:
        raise ValueError
    lines = []
    for line in children:
        if line.startswith(" " * width):
            lines.append(line[width:])
        elif _plain(line):
            raise ValueError
    values = {}
    for _, key, content, tail in _entries(lines):
        if key in values:
            raise ValueError
        values[key] = _scalar(content, tail)
    return values


def _prose(body):
    """Ignore common Markdown code examples when locating unfinished name substitutions."""
    lines, fence = [], ""
    for line in body.splitlines():
        if fence:
            if line.strip().startswith(fence) and not line.strip().strip(fence[0]):
                fence = ""
            continue
        marker = re.match(r"\s*(`{3,}|~{3,})", line)
        if marker:
            fence = marker[1]
            continue
        lines.append(re.sub(r"`[^`]+`", "", line))
    return "\n".join(lines)


def parse_frontmatter(text, errors, advice, *, strict=False, extensions=None):
    """Return validated fields and body. Leave invalid required fields empty."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    match = re.match(r"\A---[ \t]*\n(.*?)^---[ \t]*(?:\n|\Z)", text, re.S | re.M)
    fields = {"name": "", "description": ""}
    if not match:
        errors.append("Add a delimited YAML header to SKILL.md.")
        return fields, ""
    body = text[match.end():].strip()
    if len(match[1]) > 65536:
        errors.append("Keep the portable SKILL.md header within 65,536 characters.")
        return fields, body
    seen = set()
    try:
        for index, key, raw, children in _entries(match[1].split("\n")[:-1]):
            location = f"SKILL.md line {index + 2}"
            if key in seen:
                errors.append(f"{location}: duplicate frontmatter key.")
                continue
            seen.add(key)
            if key not in _FIELDS:
                diagnostics = extensions if extensions is not None else (errors if strict else advice)
                diagnostics.append(
                    f"{location}: client-specific field skipped. Move portable information to metadata.")
                continue
            try:
                if key == "metadata":
                    fields[key] = _metadata(raw, children)
                    continue
                value = _scalar(raw, children)
                if not value.strip():
                    raise ValueError
            except _FormatProblem as exc:
                errors.append(f"{location}: {exc}")
                continue
            except ValueError:
                expected = "a flat mapping of unique string keys to strings" if key == "metadata" else "a nonempty string"
                errors.append(f"{location}: use {expected} for {key}. Quote ambiguous values.")
                continue
            if key == "name" and (len(value) > 64 or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", value)):
                errors.append("Use a lowercase ASCII hyphenated name of 1–64 characters.")
            elif key == "description" and (len(value) > 1024 or re.search("[<>]", value)):
                errors.append("Supply a description of 1–1024 characters without angle brackets.")
            elif key == "compatibility" and len(value) > 500:
                errors.append("Keep compatibility within 500 characters.")
            else:
                fields[key] = value
    except _FormatProblem as exc:
        errors.append(f"SKILL.md: {exc}")
        return fields, body
    except ValueError:
        errors.append("Malformed frontmatter key or indentation. Use one top-level key per line.")
        return fields, body
    for key in ("name", "description"):
        if key not in seen:
            errors.append(f"Add the required {key} field.")
    visible = re.sub(r"<!--.*?-->", "", body, flags=re.S)
    if not visible.strip() or re.search(r"\[TODO:", text, re.I) or "<skill-name>" in match[1].lower():
        errors.append("Complete the instructions and remove scaffold placeholders.")
    elif "<skill-name>" in visible.lower():
        prose = _prose(visible)
        if "<skill-name>" in prose.lower() or not re.search(r"\w", prose):
            errors.append("Replace the skill name placeholder in the instructions.")
        else:
            advice.append("Check that skill name placeholders in code examples are intentional.")
    if len(body.splitlines()) > 500:
        advice.append("Move conditional detail out of the long instruction file.")
    if fields["name"] in ("synced", "anthropic-skills"):
        advice.append("Review the client-specific reserved name.")
    if "allowed-tools" in fields:
        advice.append("Review the allowed-tools permissions and support in each client.")
    return fields, body


def frontmatter(text, errors, advice, *, strict=False):
    """Compatibility API for callers that only need the required fields."""
    fields, body = parse_frontmatter(text, errors, advice, strict=strict)
    return fields["name"], fields["description"], body
