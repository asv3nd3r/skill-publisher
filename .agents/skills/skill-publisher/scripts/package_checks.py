"""Static resource checks and an explicitly requested probe of trusted Python code."""
import ast
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile


def valid_suite(data):
    """Accept a nonempty collection of records, never arbitrary binaries or scripts."""
    try:
        obj = json.loads(data.decode("utf-8-sig"))
        rows = obj.get("evals") if isinstance(obj, dict) else obj
        if not isinstance(rows, list) or not rows:
            return False
        for row in rows:
            if not isinstance(row, dict):
                return False
            if not any(isinstance(row.get(key), str) and row[key].strip() for key in ("prompt", "input", "query")):
                return False
            if not ("expected_output" in row or "output" in row or isinstance(row.get("should_trigger"), bool)):
                return False
        return True
    except (ValueError, RecursionError):
        return False


def _path(node):
    """Read literal path components only, without evaluating Python expressions."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
        parts = []
        while isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
            if not isinstance(node.right, ast.Constant) or not isinstance(node.right.value, str):
                return ""
            parts.append(node.right.value)
            node = node.left
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "Path":
            if len(node.args) == 1 and isinstance(node.args[0], ast.Constant):
                parts.append(str(node.args[0].value))
        return "/".join(reversed(parts)).removeprefix("./")
    return ""


_PREVIEW = re.compile(r"(?:unified_diff|context_diff|\w*(?:preview|snippet))", re.I)
# Lightweight JavaScript tokens. Skip comments and simple string literals.
_JS_TOKEN = re.compile(
    r"""//[^\r\n]*|/\*.*?(?:\*/|\Z)|"(?:\\.|[^"\\\r\n])*"|'(?:\\.|[^'\\\r\n])*'"""
    r"|\s+|[\w$]+|=>|===?|!==?|.", re.S)
_JS_TEMPLATE = re.compile(r"\\.|\$\{|`|[^`\\$]+|.", re.S)
_JS_OUTPUT = {"print", "write_text", "console.log", "console.error", "console.warn",
              "console.info", "console.debug", "process.stdout.write", "process.stderr.write",
              "json.dump"}


def _js_tokens(text):
    """Keep expressions inside template literals separate from their text."""
    pos, line, braces = 0, 1, 0
    template = False
    expressions = []
    while pos < len(text):
        match = (_JS_TEMPLATE if template else _JS_TOKEN).match(text, pos)
        token = match.group()
        pos = match.end()
        start = line
        line += token.count("\n")
        if token == "`":
            # Group interpolations like arguments, including nested templates.
            yield ("(" if not template else ")"), start
            template = not template
        elif template:
            if token == "${":
                template = False
                expressions.append(braces)
                yield token, start
        elif token == "}" and expressions and expressions[-1] == braces:
            expressions.pop()
            template = True
        elif not token.isspace() and not token.startswith(("//", "/*")):
            if token == "{":
                braces += 1
            elif token == "}":
                braces = max(0, braces - 1)
            yield token, start


def _js_preview_line(text):
    """Flag preview calls in output arguments or assigned to a printed variable.

    This is a review hint. It does not resolve scopes, aliases or arbitrary JS.
    """
    depth = 0
    output_depth = None
    assigned = None
    previews = {}
    previous = path = ""
    previous_line = assignment_depth = 0
    for token, line in _js_tokens(text):
        if (assigned and line > previous_line and depth <= assignment_depth
                and token not in ("(", ".") and previous not in ("=", ".", "await")):
            assigned = None
        if token == "(":
            depth += 1
            if output_depth is None and path in _JS_OUTPUT:
                output_depth = depth
            elif _PREVIEW.fullmatch(previous):
                if output_depth is not None:
                    return previous_line
                if assigned:
                    previews[assigned] = previous_line
        elif token == ")":
            if depth == output_depth:
                output_depth = None
            depth = max(0, depth - 1)
        elif token == "=":
            assignment_depth = depth
            assigned = path if path.replace("$", "_").isidentifier() else None
        elif token in (";", "return", "function", "let", "var", "const", "=>", "}"):
            assigned = None
        elif output_depth is not None and previous != "." and token in previews:
            return previews[token]
        # Only a short dotted name is needed to identify an output function.
        if token == "." or previous == ".":
            path = (path + token)[-32:]
        else:
            path = token
        previous, previous_line = token, line
    return None


def _preview_line(name, text):
    if name.endswith((".js", ".cjs", ".mjs")):
        return _js_preview_line(text)
    if re.search(r"\b(?:print|console\.log|write_text|json\.dump)\s*\(", text):
        for i, line in enumerate(text.splitlines(), 1):
            if re.search(r"\b(?:unified_diff|context_diff|\w*preview|\w*snippet)\s*\(", line, re.I):
                return i
    return None


def inspect_scripts(payload, errors, advice):
    dependencies, privacy, review = {}, [], []
    for name, data in payload.items():
        if not name.startswith("scripts/") or not name.endswith((".py", ".js", ".cjs", ".mjs", ".sh")):
            continue
        if len(data) > 1024**2:
            review.append(name)
            continue
        text = data.decode("utf-8", "replace")
        # Record locations only. A preview or diff can be intentional.
        line = _preview_line(name, text)
        if line is not None:
            privacy.append(dict(file=name, line=line, reason="Possible raw preview or diff in output"))
        if not name.endswith(".py"):
            continue
        try:
            tree = ast.parse(data)
        except (SyntaxError, ValueError, RecursionError):
            review.append(name)
            continue
        paths = set()
        reads = set()
        parents = {child: parent for parent in ast.walk(tree) for child in ast.iter_child_nodes(parent)}
        for node in ast.walk(tree):
            parent = parents.get(node)
            if isinstance(parent, ast.Attribute) and parent.attr in ("write_text", "write_bytes", "mkdir", "touch"):
                continue
            if isinstance(parent, ast.BinOp) and isinstance(parent.op, ast.Div):
                continue
            if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
                path = _path(node)
            elif isinstance(node, ast.Call) and node.args:
                func = getattr(node.func, "id", getattr(node.func, "attr", ""))
                if func not in ("open", "Path", "joinpath", "join"):
                    continue
                if func == "open":
                    mode = node.args[1] if len(node.args) > 1 else next(
                        (kw.value for kw in node.keywords if kw.arg == "mode"), None)
                    if mode is not None and any(c in _path(mode) for c in "wax"):
                        continue
                args = node.args[:1] if func == "open" else node.args
                parts = [_path(arg) for arg in args]
                if func == "join" and len(parts) > 1 and not parts[0]:
                    parts = parts[1:]
                if not all(parts):
                    continue
                path = "/".join(parts).removeprefix("./")
            else:
                continue
            if re.fullmatch(r"(?:evals|assets|references|scripts)/[\w./ -]+\.\w+", path):
                paths.add(path)
                if ((isinstance(node, ast.Call) and getattr(node.func, "id", "") == "open")
                        or (isinstance(parent, ast.Attribute) and parent.attr in ("read_text", "read_bytes"))
                        or path.startswith("evals/")):
                    reads.add(path)
        if paths:
            dependencies[name] = sorted(paths)
            for path in sorted(paths - payload.keys()):
                if path in reads:
                    errors.append(f"Missing script resource {path} referenced by {name}.")
                else:
                    advice.append(f"Verify possible input or output path {path} in {name}.")
    if privacy:
        advice.append("Review possible disclosure in diagnostic output using synthetic inputs. See privacy_review.")
    if review:
        advice.append("Review scripts skipped by static resource analysis.")
    return dict(dependencies=dependencies, privacy_review=privacy, skipped=review,
                eval_files=sorted(p for p in payload if p.startswith("evals/")))


def probe(payload, script, arguments, expected):
    """This is a trusted-code tool, not a sandbox. No output values are returned."""
    if script not in payload or not script.startswith("scripts/") or not script.endswith(".py"):
        raise ValueError("Select an installed Python script.")
    if not isinstance(expected, dict) or not expected:
        raise ValueError("Provide a nonempty JSON object of expected top-level fields.")
    with tempfile.TemporaryDirectory(prefix="publisher probe ") as temp:
        root = Path(temp) / "skill"
        for rel, data in payload.items():
            path = root / rel
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_bytes(data)
        env = {k: os.environ[k] for k in ("PATH", "SystemRoot", "WINDIR") if k in os.environ}
        env.update(HOME=temp, USERPROFILE=temp, TMPDIR=temp, TEMP=temp, TMP=temp)
        with tempfile.TemporaryFile() as out:
            result = subprocess.run([sys.executable, "-IB", script, *arguments], cwd=root, env=env,
                                    stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.DEVNULL, timeout=20)
            if result.returncode or out.tell() > 1024**2:
                raise ValueError("Command failed or exceeded the output limit.")
            out.seek(0)
            observed = json.load(out)
        if not isinstance(observed, dict) or any(
                k not in observed or json.dumps(observed[k], sort_keys=True) != json.dumps(v, sort_keys=True)
                for k, v in expected.items()):
            raise ValueError("Unexpected command output.")
