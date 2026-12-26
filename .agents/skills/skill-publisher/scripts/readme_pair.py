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
_ZIP = re.compile(r"https://github\.com/[\w.-]+/[\w.-]+/releases/latest/download/[^\s)?#]+\.zip(?=[\s)?#]|$)")


def _normalize(value):
    return " ".join(value.casefold().split())


def _sections(text, first):
    """Collect visible level-two sections and separate complete prompt fences."""
    lines, request = {}, ""
    section, fence = "", ""
    for raw in text.splitlines():
        if not raw.strip(" \t") or raw.startswith(("    ", "\t")):
            lines.setdefault(section, []).append("")
            continue
        line = raw.strip()
        if fence:
            if line.startswith(fence) and not line.strip(fence[0]):
                if section == first and prompt and content and not request:
                    request = " ".join(content)
                    # Only prose following the first task can describe the result.
                    lines[first] = []
                fence = ""
            elif prompt:
                content.append(line)
            continue
        marker = re.match(r"^(`{3,}|~{3,})(.*)", line)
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
    """Require two exchanges in a single quote. A final open question is fine."""
    conversations, turns = set(), []
    for line in [*lines, ""]:
        if line == ">":
            continue
        if line.startswith("> "):
            role = user if len(turns) % 2 == 0 else agent
            prefix = f"> **{role}** · "
            value = _normalize(line[len(prefix):])
            if line.startswith(prefix) and re.search(r"\w", value):
                turns.append(value)
            else:
                turns.clear()
            continue
        if len(turns) >= 4 and turns[0] != turns[2]:
            conversations.add((turns[0], turns[2]))
        turns.clear()
    return len(conversations)


def inspect_pair(english, russian):
    """Return structural observations and fixed diagnostics without quoting user text."""
    files, issues, targets = {}, [], []
    for name, text in zip(_FORMATS, (english, russian)):
        switch, first, ask, follow, user, agent, letters = _FORMATS[name]
        visible = re.sub(r"<!--.*?(?:-->|\Z)", "", text, flags=re.S)
        lines, request = _sections(visible, first)
        result = dict(
            present=bool(visible.strip()),
            switch=next((s.rstrip() for s in visible.splitlines() if s.strip()), "") == switch,
            first_request=bool(re.search(letters, request)),
            expected_result=bool(request) and any(re.search(letters, s) for s in lines.get(first, ())),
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
        targets.append(({s.rstrip(".").lower() for s in _INSTALL.findall(visible)}, set(_ZIP.findall(visible))))
    if len(targets) == 2:
        if targets[0] != targets[1]:
            issues.append("Align Skills CLI repository names and latest ZIP URLs across both READMEs.")
        for metric in ("prompts", "conversations"):
            if files["README.md"][metric] != files["README.ru.md"][metric]:
                issues.append(f"Match the number of {metric} across both READMEs.")
    return dict(status="PASS" if not issues else "INCOMPLETE", files=files, issues=issues)
