"""Offline snapshots including the Telegram Reader capacity incident."""
import importlib.util
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch

scripts = Path(__file__).resolve().parents[1] / ".agents/skills/skill-publisher/scripts"
spec = importlib.util.spec_from_file_location("ci_snapshot", scripts / "ci_snapshot.py")
ci = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ci)


class Snapshot(unittest.TestCase):
    def setUp(self):
        self.run_data = dict(id=11, run_attempt=2, repository={"full_name": "owner/demo"},
                             head_sha="a"*40, name="Tests", status="completed", conclusion="success")
        self.jobs = [dict(name=name, id=i, run_id=11, head_sha="a"*40, status="completed",
                          conclusion="success", runner_id=3, steps=[{"conclusion": "success"}])
                     for i, name in enumerate(("Linux", "macOS"), 1)]
        self.mac = self.jobs[-1]

    def inspect(self, notes=None, final=None, count=None):
        responses = [self.run_data, dict(total_count=len(self.jobs) if count is None else count,
                                        jobs=self.jobs), notes if notes is not None else final or self.run_data]
        with patch.object(ci, "_get", side_effect=responses) as get:
            result = ci.inspect_run("owner/demo", "11", "a"*40, ["Linux", "macOS"], {"run_id": "11"})
            self.assertEqual(len({call.args[1] for call in get.call_args_list}), 1)
            return result

    def test_complete_matrix(self):
        self.assertEqual(self.inspect()["status"], "PASS")

    def test_restarted_during_check(self):
        self.assertEqual(self.inspect(final=dict(self.run_data, run_attempt=3))["status"], "UNKNOWN")

    def test_missing_job_on_green_run(self):
        self.jobs.pop()
        self.assertEqual(self.inspect()["missing"], ["macOS"])
        self.assertEqual(self.inspect()["status"], "UNKNOWN")

    def test_partial_or_duplicate_list(self):
        self.assertEqual(self.inspect(count=101)["status"], "UNKNOWN")
        self.jobs.append(self.mac)
        self.assertEqual(self.inspect()["status"], "UNKNOWN")

    def test_wrong_commit(self):
        self.mac["head_sha"] = "b"*40
        self.assertEqual(self.inspect()["status"], "FAIL")

    def test_wrong_repository(self):
        self.run_data["repository"]["full_name"] = "another/project"
        self.assertEqual(self.inspect()["status"], "FAIL")

    def test_different_reviewed_run(self):
        with patch.object(ci, "_get") as get:
            self.assertEqual(ci.inspect_run("owner/demo", "11", "a"*40, ["Linux"],
                                            {"run_id": "12"})["status"], "FAIL")
            get.assert_not_called()

    def test_queued_and_real_failure(self):
        self.mac.update(status="queued", conclusion=None, steps=[], runner_id=None)
        self.run_data.update(status="queued", conclusion=None)
        d = self.inspect()
        self.assertEqual(d["jobs"][1]["reason"], "waiting_for_runner")
        self.assertEqual(d["status"], "UNKNOWN")
        self.jobs[0]["steps"][0]["conclusion"] = "failure"
        self.assertEqual(self.inspect()["status"], "FAIL")

    def test_capacity_needs_confirmation(self):
        self.mac.update(conclusion="cancelled", steps=[], runner_id=0)
        self.run_data.update(conclusion="failure")
        self.assertEqual(self.inspect(notes=[])["jobs"][1]["reason"], "cancelled_before_start")
        d = self.inspect(notes=[{"message": "The job was not acquired by Runner of type hosted even after multiple attempts"}])
        self.assertEqual(d["jobs"][1]["reason"], "runner_unavailable")
        self.assertEqual(d["status"], "UNKNOWN")

    def test_started_failure_and_timeout(self):
        for conclusion in ("failure", "timed_out"):
            self.mac.update(conclusion=conclusion)
            self.assertEqual(self.inspect()["status"], "FAIL")

    def test_skipped_and_cancelled(self):
        for conclusion in ("cancelled", "skipped", "neutral"):
            self.mac.update(conclusion=conclusion)
            self.assertEqual(self.inspect()["status"], "UNKNOWN")

    def test_timeout_does_not_retry(self):
        with patch.object(ci.subprocess, "run", side_effect=subprocess.TimeoutExpired("gh", 20)) as call:
            result = ci.inspect_run("owner/demo", "11", "a"*40, ["Linux"], {})
            self.assertEqual(result["status"], "UNKNOWN")
            self.assertEqual(call.call_count, 1)
            self.assertLessEqual(call.call_args.kwargs["timeout"], 20)
            self.assertIn("GET", call.call_args.args[0])

    def test_expired_budget_never_spawns(self):
        with patch.object(ci.subprocess, "run") as call, self.assertRaises(TimeoutError):
            ci._get("unused", 0)
        call.assert_not_called()

    def test_empty_steps_are_not_proof(self):
        self.mac["steps"] = []
        self.assertEqual(self.inspect()["status"], "UNKNOWN")

    def test_unknown_state_cannot_pass(self):
        self.mac.update(status="passed", conclusion=None)
        self.assertEqual(self.inspect()["status"], "UNKNOWN")

    def test_contradictory_counts(self):
        responses = [self.run_data, dict(total_count=2, jobs=self.jobs)]
        with patch.object(ci, "_get", side_effect=responses):
            result = ci.inspect_run("owner/demo", "11", "a"*40, ["Linux", "macOS"],
                                    {"run_id": "11", "status": "PASS", "executed": 1})
            self.assertEqual(result["status"], "FAIL")
