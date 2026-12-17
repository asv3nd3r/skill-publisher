"""Evaluate release evidence without running target code. Live CI is opt-in."""
import hashlib
import json
from datetime import datetime, timezone

CLIENTS = ("codex", "claude-code", "antigravity")
STAGES = ("placement", "discovery", "activation", "near_miss", "success", "failure")


def outcome(status, detail):
    return dict(status=status, detail=detail)


def rules(report):
    names = ["tests", "review"]
    if report.get("has_scripts") or report["workflows"]:
        names.append("ci")
    if report.get("version_command"):
        names.append("cli_version")
    for client in report["targets"]:
        names.extend(client + "." + stage for stage in STAGES)
    return names


def binding(report):
    return dict(schema=1, repository=report.get("repository"),
                version=report.get("candidate_version") or report.get("expected_version"),
                commit=report["preflight"]["source"]["head"],
                zip_sha256=report.get("verified_zip", {}).get("sha256"),
                channels=report["channels"], clients=report["targets"])


def template(report):
    checks = {}
    for name in rules(report):
        row = dict(status="UNKNOWN", case="", expected="", observed="", source="", timestamp="")
        if "." in name:
            row["client_version"] = ""
        if name.endswith(".placement"):
            row["installer_version"] = ""
        if name in ("ci", "tests"):
            row.update(executed=0, failed=0, skipped=0)
        if name == "ci":
            row["run_id"] = ""
        checks[name] = row
    return dict(**binding(report), checks=checks)


def _unique(items):
    data = dict(items)
    if len(items) != len(data):
        raise ValueError()
    return data


def _load(repo, args, report):
    if not args.evidence:
        return outcome("UNKNOWN", "No independent results supplied."), {}
    if not args.evidence_sha256:
        return outcome("UNKNOWN", "Provide a digest from a trusted reviewer or job."), {}
    try:
        path = args.evidence.resolve(strict=True)
        if path.is_relative_to(repo) or not path.is_file() or path.stat().st_size > 1048576:
            raise ValueError()
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != args.evidence_sha256.lower():
            return outcome("FAIL", "Evidence digest mismatch."), {}
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
        expected = binding(report)
        if not isinstance(data, dict) or set(data) != set(expected) | {"checks"}:
            raise ValueError()
        if not all(expected.values()):
            return outcome("UNKNOWN", "Complete the release inputs before importing evidence."), {}
        if any(type(data[k]) is not type(v) or data[k] != v for k, v in expected.items()):
            return outcome("FAIL", "Evidence does not match this candidate and scope."), {}
        checks = data["checks"]
        if not isinstance(checks, dict) or set(checks) - set(rules(report)):
            raise ValueError()
        return dict(outcome("PASS", "Binding and supplied digest match."), sha256=args.evidence_sha256), checks
    except (OSError, RuntimeError, ValueError, RecursionError):
        return outcome("FAIL", "Expected a valid external evidence file up to 1 MiB."), {}


def _assess(name, row, fields, version, committed_at):
    if not isinstance(row, dict) or set(row) - set(fields):
        return outcome("FAIL", "Invalid observation fields.")
    status = row.get("status", "UNKNOWN")
    if status == "UNKNOWN":
        return outcome("UNKNOWN", "Observation missing or incomplete.")
    if status == "FAIL":
        return outcome("FAIL", "External check reported failure.")
    if status != "PASS":
        return outcome("FAIL", "Unsupported status for a required check.")
    for field, default in fields.items():
        value = row.get(field)
        if type(default) is int:
            if type(value) is not int or value < 0:
                return outcome("FAIL", "Required counts must be nonnegative integers.")
        elif (not isinstance(value, str) or not any(c.isprintable() and not c.isspace() for c in value)
              or value.strip().lower() in ("unknown", "n/a", "tbd", "todo", "null", "none")):
            return outcome("UNKNOWN", "Missing observation field " + field + ".")
    try:
        when = datetime.fromisoformat(row["timestamp"].removesuffix("Z") +
                                      ("+00:00" if row["timestamp"].endswith("Z") else ""))
        if (when.tzinfo is None or when > datetime.now(timezone.utc)
                or (committed_at is not None and when.timestamp() < committed_at)):
            raise ValueError()
    except (OSError, ValueError, OverflowError):
        return outcome("FAIL", "Expected a timestamp with timezone between commit and review.")
    if name in ("ci", "tests"):
        if row["failed"]:
            return outcome("FAIL", "Required checks failed.")
        if not row["executed"] or row["skipped"]:
            return outcome("UNKNOWN", "Required checks skipped or no executions.")
    if name == "cli_version" and (row["observed"] != version or row["expected"] != version):
        return outcome("FAIL", "Installed CLI version differs from the candidate.")
    return outcome("PASS", "Reviewed observation accepted.")


def evaluate(repo, args, report, inspect_run=None):
    """Strict packaging and observed behavior have separate decisions."""
    checks = dict(report["preflight"])
    checks["package"] = (outcome("FAIL", "Resolve package or comparison errors.") if report["package_errors"]
                         else outcome("PASS", "Package checks passed."))
    checks["policy"] = (outcome("FAIL", "Resolve strict publisher requirements.") if report["policy_issues"]
                        else outcome("PASS", "Publisher policy passed."))
    scoped = args.gate and args.repo and args.expect_version and report.get("manifest_verified")
    checks["candidate"] = (outcome("PASS", "ZIP and manifest verified against explicit inputs.") if scoped
                           else outcome("UNKNOWN", "Use audit --gate with --repo, --expect-version, --zip and --manifest."))
    delta = report["comparisons"].get("folder_vs_package", {}).get("status")
    if "folder" not in report["channels"]:
        checks["folder"] = outcome("N/A", "Only the ZIP channel was selected.")
    elif delta == "different":
        checks["folder"] = outcome("FAIL", "Directory and ZIP deliver different files.")
    elif delta == "match":
        checks["folder"] = outcome("PASS", "Directory and ZIP inventories agree.")
    else:
        checks["folder"] = outcome("UNKNOWN", "No folder comparison.")
    if args.gate:
        checks["evidence"], rows = _load(repo, args, report)
    else:
        checks["evidence"], rows = outcome("UNKNOWN", "Release gate was not requested."), {}
    for name, fields in template(report)["checks"].items():
        checks[name] = _assess(name, rows.get(name, {}), fields, report.get("expected_version"),
                               checks["source"].get("committed_at"))
    for client in report["targets"]:
        names = [client + "." + stage for stage in STAGES]
        versions = {rows[name]["client_version"] for name in names if checks[name]["status"] == "PASS"}
        if len(versions) > 1:
            checks[client] = outcome("FAIL", "Client versions differ between stages.")
    if "ci" not in checks:
        checks["ci"] = outcome("N/A", "Instructions only, no configured workflow. Scenario tests required.")
    if getattr(args, "ci_run", None):
        live = inspect_run(args.repo, args.ci_run, checks["source"].get("head"),
                           args.require_job, rows.get("ci") if isinstance(rows.get("ci"), dict) else {})
        report["ci_snapshot"] = live
        checks["ci_live"] = outcome(live["status"], live["detail"])
        if checks["ci"]["status"] == "N/A":
            checks["ci"] = outcome("UNKNOWN", "A requested workflow requires independent CI evidence.")
    if "cli_version" not in checks:
        checks["cli_version"] = outcome("N/A", "No documented version command detected or requested.")
    for client in CLIENTS:
        if client not in report["targets"]:
            checks[client] = outcome("N/A", "Outside the selected clients.")
    states = {item["status"] for item in checks.values()}
    status = "FAIL" if "FAIL" in states else "UNKNOWN" if "UNKNOWN" in states else "PASS"
    report["gate"] = dict(requested=args.gate, status=status, checks=checks)


def lines(report):
    result = report["gate"]
    rows = ["", "## Release gate · " + result["status"], "",
            "Scope · " + ", ".join(report["targets"]) + " · " + ", ".join(report["channels"]),
            "", "| Check | Status | Reason |", "|---|---|---|"]
    for name, item in result["checks"].items():
        if not result["requested"] and ("." in name or item["status"] == "N/A"):
            continue
        rows.append(f"| {name} | {item['status']} | {item['detail']} |")
    if "ci_snapshot" in report:
        live = report["ci_snapshot"]
        rows += ["", "## GitHub Actions", "", live["url"]]
        for job in live["jobs"]:
            rows.append("- " + repr(job["name"]) + " — " + job["reason"])
        for name in live["missing"]:
            rows.append("- " + repr(name) + " — missing")
    source = report["preflight"]["source"]
    if source.get("changed"):
        rows += ["", "Release inputs differing from HEAD", *[f"- `{path}`" for path in source["changed"]]]
    if not result["requested"]:
        rows += ["", "Use `audit --gate` for a release decision with per-client observations."]
    return rows
