"""One read-only GitHub Actions snapshot. Never schedule or cancel work."""
import json
import os
import subprocess
import time

BUDGET = 20
FAILURES = {"failure", "timed_out", "action_required", "startup_failure"}


def _get(path, deadline):
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError()
    raw = subprocess.run(
        ["gh", "api", "--hostname", "github.com", "--method", "GET", path],
        env=dict(os.environ, GH_PROMPT_DISABLED="1", GH_NO_UPDATE_NOTIFIER="1"),
        stdin=subprocess.DEVNULL, capture_output=True, check=True, timeout=remaining)
    return json.loads(raw.stdout)


def inspect_run(repo, run_id, head, required, evidence):
    """Keep remote status and independent evidence separate. Neither substitutes for the other."""
    deadline = time.monotonic() + BUDGET
    path = f"repos/{repo}/actions/runs/{run_id}"
    report = dict(run_id=run_id, url=f"https://github.com/{repo}/actions/runs/{run_id}",
                  required=required, jobs=[], missing=[], budget_seconds=BUDGET)

    def result(status, detail):
        return dict(report, status=status, detail=detail)

    if not head:
        return result("UNKNOWN", "Cannot bind the run without a local HEAD.")
    if evidence.get("run_id") and str(evidence["run_id"]) != run_id:
        return result("FAIL", "CI evidence identifies a different run.")
    try:
        run = _get(path, deadline)
        if (str(run["id"]) != run_id or run["head_sha"] != head or
                run["repository"]["full_name"].lower() != repo.lower()):
            return result("FAIL", "GitHub run does not match the repository and commit.")
        report.update(commit=head, attempt=run["run_attempt"], workflow=run["name"],
                      state=run["status"], conclusion=run["conclusion"])
        page = _get(path + "/jobs?filter=latest&per_page=100", deadline)
        jobs = page["jobs"]
        if not isinstance(jobs, list):
            raise ValueError()
        names = []
        failed = False
        for job in jobs:
            name = job["name"]
            if (str(job["run_id"]) != run_id or job["head_sha"] != head or
                    not isinstance(name, str) or not name):
                return result("FAIL", "Unexpected job identity or commit.")
            names.append(name)
            state, conclusion = job["status"], job["conclusion"]
            steps = job.get("steps") or []
            reason = "pending"
            if conclusion in FAILURES or any(step.get("conclusion") in FAILURES for step in steps):
                failed = True
                reason = "failed"
            elif state == "completed" and conclusion == "success" and steps and all(
                    step.get("conclusion") in ("success", "skipped") for step in steps
                    ) and any(step.get("conclusion") == "success" for step in steps):
                reason = "passed"
            elif state in ("queued", "waiting", "pending", "requested") and not job.get("runner_id"):
                reason = "waiting_for_runner"
            elif conclusion == "cancelled" and not job.get("runner_id") and not steps:
                reason = "cancelled_before_start"
            elif state == "completed":
                reason = "incomplete"
            report["jobs"].append(dict(name=name, id=job["id"], state=state,
                                       conclusion=conclusion, reason=reason))
        report["missing"] = sorted(set(required) - set(names))
        if failed:
            return result("FAIL", "A job or step failed. Inspect the log before retrying.")
        if not jobs or len(jobs) != page["total_count"] or len(names) != len(set(names)):
            return result("UNKNOWN", "Incomplete or ambiguous job list. Review the full matrix.")
        incomplete = [job for job in report["jobs"] if job["reason"] != "passed"]
        if incomplete or report["missing"]:
            # A cancelled workflow alone does not establish a capacity incident.
            for item in incomplete:
                if item["reason"] == "cancelled_before_start" and type(item["id"]) is int:
                    notes = _get(f"repos/{repo}/check-runs/{item['id']}/annotations?per_page=100", deadline)
                    messages = [note["message"].lower() for note in notes]
                    if any("not acquired by runner" in msg for msg in messages):
                        item["reason"] = "runner_unavailable"
                    break
            return result("UNKNOWN", "Incomplete CI. Stop waiting and resume on the same commit.")
        if run["conclusion"] in FAILURES:
            return result("FAIL", "GitHub reported a workflow failure.")
        if run["status"] != "completed" or run["conclusion"] != "success":
            return result("UNKNOWN", "Workflow completion is unconfirmed.")
        if evidence.get("status") == "PASS" and evidence.get("executed") != len(required):
            return result("FAIL", "Reviewed job count differs from the required matrix.")
        final = _get(path, deadline)
        if any(final[k] != run[k] for k in ("id", "run_attempt", "head_sha", "status", "conclusion")):
            return result("UNKNOWN", "Run changed during verification.")
        return result("PASS", "All listed and required jobs succeeded. Reviewed evidence is still required.")
    except (OSError, subprocess.SubprocessError, ValueError, TypeError, KeyError, AttributeError, RecursionError):
        return result("UNKNOWN", "Unable to verify GitHub Actions within the snapshot budget.")
