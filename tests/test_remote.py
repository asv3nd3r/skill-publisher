"""Offline simulations of public installs. No credentials, GitHub or Skills CLI required."""
import hashlib
import json
from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest
from unittest import mock


SCRIPTS = Path(__file__).resolve().parents[1] / ".agents/skills/skill-publisher/scripts"
REMOTE = runpy.run_path(str(SCRIPTS / "remote.py"))
ENTRY = ".agents/skills/demo/SKILL.md"
COMMIT = "a" * 40


class RemoteTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="public check ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root / "home").mkdir()
        self.report = dict(name="demo", repository="demo/demo-skill", entries=[ENTRY],
                           checks={"skills": {"version": "1.11.0"}}, blockers=[], recommendations=[],
                           tag={"name": "v1.0.0", "commit": COMMIT},
                           folder_index={"SKILL.md": {"sha256": hashlib.sha256(b"live").hexdigest()}})
        self.lock, self.calls = {}, []
        self.release, self.live = b"old", b"live"
        self.default_commit = "b" * 40

    def run_fake(self, args, *, env, stdin, **kwargs):
        self.assertNotIn("GH_TOKEN", env)
        self.assertNotIn("SSH_AUTH_SOCK", env)
        self.assertEqual(env["GIT_SSH_COMMAND"], "false")
        self.assertEqual(env["HOME"], str(self.root / "home"))
        self.assertEqual(stdin, subprocess.DEVNULL)
        if args[0] == "git":
            self.assertIn("ls-tree", args)
            self.assertEqual(args[-1], COMMIT)
            oid = hashlib.sha1(b"blob 3\0old").hexdigest()
            tree = f"100644 blob {oid}\t{ENTRY}\0" + f"100644 blob {oid}\tLICENSE\0"
            return subprocess.CompletedProcess(args, 0, tree.encode())
        self.calls.append(args[2])
        self.assertEqual(args[args.index("-a") + 1:args.index("--copy")],
                         self.report.get("targets", ["codex", "claude-code", "antigravity"]))
        project = kwargs["cwd"]
        self.assertEqual(project.parent, self.root)
        self.assertEqual(list(project.iterdir()), [])
        tagged = "--skill" in args
        record = dict(source="demo/demo-skill", installMode="copy", sourceType="github",
                      skillPath=ENTRY, commit=COMMIT if tagged else self.default_commit)
        if tagged:
            record["ref"] = "v1.0.0"
            record.update(self.lock)
        lock = dict(version=2, skills={"demo": record})
        (project / "skills-lock.json").write_text(json.dumps(lock))
        for base in (".agents", ".claude"):
            skill = project / base / "skills/demo/SKILL.md"
            skill.parent.mkdir(parents=True)
            skill.write_bytes(self.release if tagged else self.live)
        return subprocess.CompletedProcess(args, 0)

    def check(self, runner=None):
        env = {"GH_TOKEN": "omitted", "SSH_AUTH_SOCK": "omitted"}
        with mock.patch.object(subprocess, "run", side_effect=runner or self.run_fake):
            REMOTE["public_install"](["skills"], env, self.root, self.root, self.report)
        return self.report["checks"]["public"]

    def test_selected_public_install_only_checks_in_scope_clients(self):
        self.report["targets"] = ["claude-code"]
        result = self.check()
        for key in ("tagged", "default"):
            self.assertEqual(set(result[key]["clients"]), {"Claude Code"})

    def test_tag_and_default_have_independent_baselines(self):
        result = self.check()
        self.assertEqual(result["status"], "passed")
        self.assertEqual(self.calls, ["demo/demo-skill@v1.0.0", "demo/demo-skill"])
        self.assertEqual(set(result["tagged"]["clients"]), {"Codex", "Antigravity", "Claude Code"})
        self.assertEqual(result["default"]["clients"]["Claude Code"]["bytes"], 4)
        self.assertIn(COMMIT, "\n".join(REMOTE["public_lines"](self.report)))

    def test_wrong_commit_is_rejected_even_with_identical_bytes(self):
        self.lock["commit"] = "f" * 40
        self.assertEqual(self.check()["tagged"]["status"], "failed")
        self.assertTrue(self.report["blockers"])

    def test_wrong_lock_path_is_rejected(self):
        self.lock["skillPath"] = "other/SKILL.md"
        self.assertEqual(self.check()["tagged"]["status"], "failed")

    def test_same_commit_cannot_produce_two_different_installations(self):
        self.default_commit = COMMIT
        self.assertEqual(self.check()["status"], "different")
        self.assertTrue(self.report["strict_issues"])

    def test_changed_tagged_bytes_block(self):
        self.release = b"live"
        result = self.check()
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["tagged"]["clients"]["Codex"]["changed"], ["SKILL.md"])
        self.assertTrue(self.report["blockers"])

    def test_unreleased_edits_are_advisory(self):
        self.live = b"old"
        self.default_commit = COMMIT
        self.assertEqual(self.check()["status"], "different")
        self.assertFalse(self.report["blockers"])
        self.assertFalse(self.report.get("strict_issues"))
        self.assertTrue(self.report["recommendations"])

    def test_unavailable_tag_does_not_mask_default_check(self):
        del self.report["tag"]["commit"]
        result = self.check()
        self.assertEqual(result["status"], "unavailable")
        self.assertEqual(result["default"]["status"], "passed")
        self.assertEqual(self.calls, ["demo/demo-skill"])

    def test_cli_timeout_is_unverified(self):
        self.assertEqual(self.check(subprocess.TimeoutExpired("skills", 1))["status"], "unavailable")
        self.assertFalse(self.report["blockers"])

    def test_repository_cannot_be_a_cli_option(self):
        self.report["repository"] = "--global/demo"
        self.check()
        self.assertFalse(self.calls)
        self.assertTrue(self.report["blockers"])

    def test_linked_install_tree_is_rejected(self):
        try:
            (self.root / "alias").symlink_to(self.root / "home", target_is_directory=True)
        except (NotImplementedError, OSError):
            self.skipTest("Directory links unavailable")
        with self.assertRaises(ValueError):
            REMOTE["_compare"](self.root, "alias", {}, None)


if __name__ == "__main__":
    unittest.main()
