"""Offline structural checks for the paired README templates."""
import re


_FORMATS = {
    "README.md": ("**English** · [Русский](README.ru.md)", "First request", "What to ask",
                  "Follow-up questions", "You", "Agent", r"[A-Za-z]"),
    "README.ru.md": ("[English](README.md) · **Русский**", "Первый запрос", "О чём спросить",
                     "Как продолжить разговор", "Вы", "Агент", r"[А-Яа-яЁё]"),
}
_MARKER = re.compile(r"\{\{SP_[A-Z0-9_]+\}\}")
_INSTALL = re.compile(r"\bnpx skills add (?:https://github\.com/)?([\w-]+/[\w.-]+)")
_ZIP = re.compile(
    r"https://github\.com/([\w-]+/[\w.-]+)/releases/latest/download/"
    r"([^/\s()?#<>]+\.zip)(?=[\s)?#>]|$)", re.I)
_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)")
_HEADING = re.compile(r"^#{1,6}(?:\s|$)")


def zip_targets(visible):
    """Share the same (repository, asset) extraction for checks and packaging."""
    return _ZIP.findall(visible)


def _opening(raw):
    marker = _FENCE.match(raw)
    if marker and (marker[1][0] == "~" or "`" not in marker[2]):
        return marker
    return None


def _closes(raw, fence):
    line = raw.rstrip().lstrip(" ")
    return (not raw.startswith("    ") and line.startswith(fence)
            and not line.strip(fence[0]))


def _uncomment(raw, hidden):
    """Skip HTML comments outside matched inline code spans on this line."""
    if not hidden and "<!--" not in raw:
        return raw, False
    # A lone backtick is prose. Check for a matching run without rescanning suffixes.
    last = {len(m[0]): m.start() for m in re.finditer(r"`+", raw)}
    parts, start, span = [], 0, 0
    for match in re.finditer(r"`+|<!--|-->", raw):
        token = match[0]
        if hidden:
            if token == "-->":
                start, hidden = match.end(), False
        elif token.startswith("`"):
            if len(token) == span:
                span = 0
            elif not span and last[len(token)] > match.start():
                span = len(token)
        elif token == "<!--" and not span:
            parts.append(raw[start:match.start()])
            hidden = True
    if not hidden:
        parts.append(raw[start:])
    return "".join(parts), hidden


def visible_markdown(text):
    """Keep fenced contents literal, even when they contain comment delimiters."""
    if "<!--" not in text:
        return text
    visible, fence, hidden = [], "", False
    for raw in text.splitlines():
        if fence:
            if _closes(raw, fence):
                fence = ""
        elif not hidden and (marker := _opening(raw)):
            fence = marker[1]
        else:
            raw, hidden = _uncomment(raw, hidden)
        visible.append(raw)
    return "\n".join(visible)


def _normalize(value):
    return " ".join(value.casefold().split())


def _sections(text, first):
    """Collect visible level-two sections and separate complete prompt fences."""
    lines, request = {}, ""
    section, fence = "", ""
    for raw in text.splitlines():
        line = raw.strip()
        if fence:
            if _closes(raw, fence):
                if section == first and prompt and content and not request:
                    request = " ".join(content)
                    # Only prose following the first task can describe the result.
                    lines[first] = []
                fence = ""
            elif prompt and line:
                content.append(line)
            continue
        if not line or raw.startswith(("    ", "\t")):
            lines.setdefault(section, []).append("")
            continue
        marker = _opening(raw)
        if marker:
            fence, prompt, content = marker[1], marker[2].strip() == "text", []
            lines.setdefault(section, []).append("")
        elif line.startswith(("## ", "# ")):
            section = line[3:].strip() if line.startswith("## ") else ""
        else:
            lines.setdefault(section, []).append(line)
    return lines, request


def _examples(lines):
    """Count distinct prompts in two-column tables, ignoring headers."""
    examples = set()
    in_table = False
    for line in lines:
        if not (line.startswith("|") and line.endswith("|")):
            in_table = False
        elif re.fullmatch(r"\|\s*:?-+:?\s*\|\s*:?-+:?\s*\|", line):
            in_table = True
        elif in_table:
            cells = re.split(r"(?<!\\)\|", line[1:-1])
            if len(cells) == 2 and all(re.search(r"\w", cell) for cell in cells):
                examples.add(_normalize(cells[1]))
    return len(examples)


def _conversations(lines, user, agent):
    """Count distinct quotes with two exchanges. Wrapped lines continue a turn."""
    conversations, turns, valid = set(), [], True
    for line in [*lines, ""]:
        if line == ">":
            continue
        if line.startswith("> "):
            speaker = re.fullmatch(r"> \*\*([^*]+)\*\* ·(?: (.*))?", line)
            if speaker:
                expected = user if len(turns) % 2 == 0 else agent
                if speaker[1] != expected:
                    valid = False
                turns.append([speaker[2] or ""])
            elif turns:
                turns[-1].append(line[2:])
            else:
                valid = False
            continue
        if valid and len(turns) >= 4:
            values = [_normalize(" ".join(parts)) for parts in turns]
            if values[0] != values[2] and all(re.search(r"\w", value) for value in values):
                conversations.add((values[0], values[2]))
        turns, valid = [], True
    return len(conversations)


def _has_result(lines, letters):
    for line in lines:
        if _HEADING.match(line):
            continue
        if re.search(letters, re.sub(r"<[^<>]*>", "", line)):
            return True
    return False


def inspect_pair(english, russian):
    """Return structural observations and fixed diagnostics without quoting user text."""
    files, issues, targets = {}, [], []
    for name, text in zip(_FORMATS, (english, russian)):
        switch, first, ask, follow, user, agent, letters = _FORMATS[name]
        visible = visible_markdown(text)
        lines, request = _sections(visible, first)
        result = dict(
            present=bool(visible.strip()),
            switch=next((s.rstrip() for s in visible.splitlines() if s.strip()), "") == switch,
            first_request=bool(re.search(letters, request)),
            expected_result=bool(request) and _has_result(lines.get(first, ()), letters),
            prompts=_examples(lines.get(ask, ())),
            conversations=_conversations(lines.get(follow, ()), user, agent),
            placeholders=bool(_MARKER.search(text)),
        )
        files[name] = result
        if not result["present"]:
            issues.append(f"Supply a nonempty {name}.")
            continue
        if not result["switch"]:
            issues.append(f"Restore the top language switch in {name}.")
        if result["placeholders"]:
            issues.append(f"Replace the publisher template fields in {name}.")
        if not result["first_request"] or not result["expected_result"]:
            issues.append(f"Include a text prompt and an observable outcome under '{first}' in {name}.")
        if result["prompts"] < 3:
            issues.append(f"Show at least three distinct prompts in the '{ask}' table in {name}.")
        if result["conversations"] < 2:
            issues.append(f"Show two distinct conversations with at least two exchanges each under '{follow}' in {name}.")
        commands = {s.rstrip(".").lower() for s in _INSTALL.findall(visible)}
        targets.append((commands, {(repo.lower(), asset) for repo, asset in zip_targets(visible)}))
    if len(targets) == 2:
        if targets[0] != targets[1]:
            issues.append("Align Skills CLI repository names and latest ZIP URLs across both READMEs.")
        for metric in ("prompts", "conversations"):
            if files["README.md"][metric] != files["README.ru.md"][metric]:
                issues.append(f"Match the number of {metric} across both READMEs.")
    return dict(status="PASS" if not issues else "INCOMPLETE", files=files, issues=issues)
