"""End-to-end release decisions on disposable projects and synthetic observations."""
import copy
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile

CLI = Path(__file__).resolve().parents[1] / ".agents/skills/skill-publisher/scripts/publish.py"


class Package(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="release checks ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
        for role in ("AUTHOR", "COMMITTER"):
            self.env[f"GIT_{role}_NAME"] = "Fixture"
            self.env[f"GIT_{role}_EMAIL"] = "42+owner@users.noreply.github.com"
        self.repo = self.root / "source"
        self.skill = self.repo / ".agents/skills/demo"
        self.skill.mkdir(parents=True)
        self.out = self.root / "build"
        self.entry = self.skill / "SKILL.md"
        self.entry.write_text("---\nname: demo\ndescription: Sum integers.\nlicense: MIT\n---\nReturn the sum.\n")
        self.log = self.repo / "CHANGELOG.md"
        self.log.write_text("## [1.0.0] - 2026-01-01\nFirst release.\n")
        (self.repo / "README.md").write_text("# Demo\nInstall with npx skills add example/demo.\n")
        for base in (self.repo, self.skill):
            (base / "LICENSE").write_bytes(b"MIT License\nExample\n")
        (self.repo / "evals").mkdir()
        self.cases = self.repo / "evals/evals.json"
        self.cases.write_text('[{"input":"2 3","output":"5"}]')
        self.common = ["--client", "codex", "--repo", "example/demo"]
        self.pack = ["prepare", self.repo, "--strict", "--version", "1.0.0", "--out", self.out]
        self.gate = ["audit", self.repo, "--gate", "--zip", self.out / "demo.zip",
                     "--manifest", self.out / "MANIFEST.json", "--expect-version", "1.0.0"]

    def invoke(self, *args, code=0):
        result = subprocess.run([sys.executable, "-IB", CLI, *map(str, args), *self.common, "--json"],
                                cwd=self.root, env=self.env, capture_output=True, timeout=30)
        self.assertEqual(result.returncode, code, (result.stderr, result.stdout[:1000]))
        if code != 2:
            return json.loads(result.stdout)

    def test_canonical_audit_without_release_evidence(self):
        self.invoke(*self.pack)
        args = ["audit", self.repo, "--require-canonical"]
        self.invoke(*args, code=2)
        path = self.out / "demo.zip"
        result = self.invoke(*args, "--zip", path)
        self.assertEqual(result["canonical_zip"],
                         {"status": "match", "sha256": hashlib.sha256(path.read_bytes()).hexdigest()})
        self.assertEqual(self.invoke(*self.gate, code=3)["canonical_zip"], result["canonical_zip"])

    def test_repacked_candidates_fail_even_with_matching_manifest(self):
        self.invoke(*self.pack)
        path = self.out / "demo.zip"
        meta = self.out / "MANIFEST.json"
        manifest = json.loads(meta.read_bytes())
        expected = manifest["sha256"]
        original = path.read_bytes()
        for variant in ("deflate", "order", "mode", "timestamp"):
            with self.subTest(variant=variant):
                with zipfile.ZipFile(path) as z:
                    items = [(i, z.read(i)) for i in z.infolist()]
                # Use the original bytes as the starting point for each change.
                if variant == "order":
                    items.reverse()
                if variant == "mode":
                    items[0][0].external_attr ^= 0o100 << 16
                if variant == "timestamp":
                    items[0][0].date_time = (2020, 1, 1, 0, 0, 0)
                with zipfile.ZipFile(path, "w") as z:
                    for info, data in items:
                        method = zipfile.ZIP_DEFLATED if variant == "deflate" else zipfile.ZIP_STORED
                        z.writestr(info, data, compress_type=method)
                raw = path.read_bytes()
                manifest.update(sha256=hashlib.sha256(raw).hexdigest(), zip_bytes=len(raw))
                meta.write_text(json.dumps(manifest), encoding="utf-8")
                args = ["audit", self.repo, "--zip", path, "--manifest", meta]
                self.assertTrue(self.invoke(*args)["manifest_verified"])
                for command in (self.gate, [*args, "--require-canonical"]):
                    result = self.invoke(*command, code=1)
                    self.assertEqual(result["canonical_zip"], {"status": "different", "sha256": expected})
                    self.assertEqual(result["package_status"], "FAIL")
                path.write_bytes(original)

    def test_snapshot_arguments_require_scope(self):
        for flags in (["--ci-run", "1"], ["--require-job", "Linux"],
                      ["--ci-run", "-1", "--require-job", "Linux"],
                      ["--ci-run", "1", "--require-job", "Linux", "--require-job", "Linux"]):
            self.invoke(*self.gate, *flags, code=2)

    def test_no_head_no_remote_decision(self):
        self.invoke(*self.pack)
        result = self.invoke(*self.gate, "--ci-run", "11", "--require-job", "Linux", code=3)
        self.assertEqual(result["gate"]["checks"]["ci_live"]["status"], "UNKNOWN")
        self.assertEqual(result["ci_snapshot"]["jobs"], [])

    def test_instruction_only_export_and_targeted_drafts(self):
        result = self.invoke(*self.pack, "--zip-only")
        self.assertEqual(result["scenario_files"], ["evals/evals.json"])
        self.assertEqual(result["gate"]["status"], "UNKNOWN")
        stages = self.invoke(*self.gate, "--zip-only", code=3)["gate"]["checks"]
        self.assertEqual(stages["source"]["status"], "UNKNOWN")
        for key in ("ci", "folder", "antigravity", "claude-code"):
            self.assertEqual(stages[key]["status"], "N/A")
            self.assertTrue(stages[key]["detail"])
        self.assertNotIn("Claude Code", (self.out / "release-notes.md").read_text(encoding="utf-8"))
        self.assertNotIn("npx skills", (self.out / "listing.md").read_text(encoding="utf-8"))

    def test_empty_or_incomplete_scenarios(self):
        for data in ("{}", "[]", '[{"prompt":"Sum 2 3"}]', "bad-json", '[{"input":"","output":""}]'):
            self.cases.write_text(data)
            self.invoke(*self.pack, code=1)
        self.assertFalse(self.out.exists())

    def test_semver_and_notes(self):
        for token in ("1.0.0rc1", "1.0.0.1", "1.0.0-", "1.0.0+bad_", "[1.0.0", "1.0.0]"):
            self.log.write_text(f"## {token}\nUnreleased.\n## 1.0.0\nOlder version.\n")
            result = self.invoke(*self.pack, code=1)
            self.assertIn("semantic versions", " ".join(result["strict_issues"]))
        self.log.write_text("## 1.0.0\n-\n")
        self.invoke(*self.pack, code=1)
        self.log.write_text("## v1.0.0-rc.2+ci.09\nAdded output.\n")
        self.pack[4] = "1.0.0-rc.2+ci.09"
        self.invoke(*self.pack)
        self.invoke(*self.gate, code=1)

    def test_explicit_requests_only(self):
        for flags in (["--evidence", self.log], ["--check-account"], ["--expect-login", "x/y"],
                      ["--gate", "--evidence-sha256", "f" * 64], ["--require-installed-match"]):
            self.invoke("audit", self.repo, *flags, code=2)
        self.invoke("audit", self.repo, "--gate", code=3)

    def test_signals_exclude_comments(self):
        (self.skill / "scripts").mkdir()
        (self.skill / "scripts/add.py").write_text("print(1)\n")
        (self.repo / "qa").mkdir()
        test = self.repo / "qa/check.py"
        test.write_text("# TODO tests\n")
        self.invoke(*self.pack, code=1)
        test.write_text("assert 2 + 3 == 5\n")
        wf = self.repo / ".github/workflows/qa.yml"
        wf.parent.mkdir(parents=True)
        wf.write_text("# jobs: none\n")
        self.invoke(*self.pack, code=1)
        wf.write_text("jobs:\n  check:\n    steps:\n      - run: echo ok # python qa/test.py\n")
        result = self.invoke(*self.pack)
        self.assertEqual(result["test_files"], ["qa/check.py"])
        self.assertFalse(result["workflow_signals"][".github/workflows/qa.yml"]["test_command"])
        self.assertEqual(result["gate"]["checks"]["ci"]["status"], "UNKNOWN")

    def test_empty_workflow_and_placeholder_license(self):
        wf = self.repo / ".github/workflows/test.yml"
        wf.parent.mkdir(parents=True)
        wf.write_bytes(b"")
        self.invoke(*self.pack, code=1)
        wf.unlink()
        for base in (self.repo, self.skill):
            (base / "LICENSE").write_bytes(b"TBD\n")
        self.invoke(*self.pack, code=1)

    def test_channel_drift(self):
        (self.skill / "LICENSE").unlink()
        self.invoke(*self.pack)
        self.assertEqual(self.invoke(*self.gate, code=1)["gate"]["checks"]["folder"]["status"], "FAIL")
        self.invoke(*self.gate, "--zip-only", code=3)

    def git(self, *args):
        subprocess.run(["git", "-C", self.repo, "-c", "user.name=Example",
                        "-c", "user.email=example@example.invalid", "-c", "commit.gpgsign=false",
                        "-c", "core.hooksPath=disabled", "-c", "core.autocrlf=false", "-c", "tag.gpgsign=false",
                        *args], env=self.env, check=True, capture_output=True)

    def fixture(self):
        (self.skill / "scripts").mkdir()
        (self.skill / "scripts/add.py").write_text("print('1.0.0')\n")
        self.entry.write_text(self.entry.read_text() + "Run `python \"scripts/add.py\" --version`.\n")
        (self.repo / "tests").mkdir()
        (self.repo / "tests/check.py").write_text("assert 2 + 3 == 5\n")
        self.git("init", "--template=")
        self.git("add", "-f", ".")
        self.git("commit", "-m", "fixture")
        self.invoke(*self.pack)
        data = json.loads((self.out / "evidence-template.json").read_bytes())
        self.assertIn("cli_version", data["checks"])
        for name, row in data["checks"].items():
            row.update(status="PASS", timestamp=datetime.now(timezone.utc).isoformat(), source="fixture-log",
                       case=name, expected="ok", observed="ok")
            if "client_version" in row:
                row["client_version"] = "2.0"
            if "installer_version" in row:
                row["installer_version"] = "3.0"
            if "executed" in row:
                row["executed"] = 2
        data["checks"]["cli_version"].update(expected="1.0.0", observed="1.0.0")
        data["checks"]["ci"]["run_id"] = "example-run-1"
        return data

    def evaluate(self, data, code, *args, inside=False):
        raw = data if isinstance(data, bytes) else json.dumps(data).encode()
        path = (self.repo if inside else self.root) / "observations.json"
        path.write_bytes(raw)
        return self.invoke(*self.gate, *args, "--evidence", path,
                           "--evidence-sha256", hashlib.sha256(raw).hexdigest(), code=code)["gate"]

    @unittest.skipUnless(shutil.which("git"), "Git required")
    def test_binding_and_trust(self):
        data = self.fixture()
        self.assertEqual(self.evaluate(data, 0)["status"], "PASS")
        path = self.root / "observations.json"
        self.invoke(*self.gate, "--evidence", path, code=3)
        self.invoke(*self.gate, "--evidence", path, "--evidence-sha256", "0" * 64, code=1)
        for key, value in (("version", "0.1.0"), ("commit", "e" * 40), ("zip_sha256", "1" * 64),
                           ("repository", "different/demo"), ("channels", ["zip"]), ("clients", []), ("schema", True)):
            self.assertEqual(self.evaluate({**data, key: value}, 1)["checks"]["evidence"]["status"], "FAIL")
        self.evaluate(b'{"schema":1,"schema":1}', 1)
        self.evaluate(b"{", 1)
        self.assertEqual(self.evaluate(data, 1, inside=True)["checks"]["evidence"]["status"], "FAIL")

    @unittest.skipUnless(shutil.which("git"), "Git required")
    def test_independent_observations(self):
        data = self.fixture()
        for key, prop, value, code in (
                ("ci", "executed", 0, 3), ("tests", "executed", True, 1), ("ci", "failed", 1, 1),
                ("ci", "timestamp", "2000-01-01T00:00:00Z", 1), ("tests", "source", "\u200b", 3),
                ("ci", "skipped", 2, 3), ("ci", "run_id", "", 3), ("tests", "source", "", 3),
                ("cli_version", "observed", "0.9.9", 1), ("review", "status", "N/A", 1),
                ("codex.activation", "status", "UNKNOWN", 3), ("codex.discovery", "timestamp", "bad", 1),
                ("codex.success", "client_version", "3.1", 1), ("codex.placement", "installer_version", "", 3)):
            with self.subTest(key=key, prop=prop):
                changed = copy.deepcopy(data)
                changed["checks"][key][prop] = value
                self.evaluate(changed, code)
        del data["checks"]["tests"]
        self.evaluate(data, 3)
        data["checks"]["codex.failure"]["status"] = "FAIL"
        self.assertEqual(self.evaluate(data, 1)["status"], "FAIL")

    @unittest.skipUnless(shutil.which("git"), "Git required")
    def test_all_clients_and_optional_personal_policy(self):
        self.common = ["--repo", "example/demo"]
        data = self.fixture()
        self.assertEqual(set(data["clients"]), {"codex", "claude-code", "antigravity"})
        self.evaluate(data, 0)
        personal = self.evaluate(data, 3, "--expect-login", "owner")
        self.assertEqual(personal["checks"]["identity"]["status"], "PASS")
        self.assertEqual(personal["checks"]["account"]["status"], "UNKNOWN")
        other = self.evaluate(data, 1, "--expect-login", "someone-else")
        self.assertEqual(other["checks"]["identity"]["status"], "FAIL")
        data["checks"]["antigravity.activation"]["status"] = "UNKNOWN"
        self.evaluate(data, 3)
        data["checks"]["claude-code.near_miss"]["status"] = "FAIL"
        self.evaluate(data, 1)

    @unittest.skipUnless(shutil.which("git"), "Git required")
    def test_tag_and_changed_release_inputs(self):
        data = self.fixture()
        self.git("tag", "v1.0.0")
        self.evaluate(data, 1)
        self.evaluate(data, 0, "--tag", "v1.0.0")
        (self.repo / "tests/check.py").write_text("assert False\n")
        gate = self.evaluate(data, 1, "--tag", "v1.0.0")
        self.assertEqual(gate["checks"]["source"]["status"], "FAIL")
        self.git("add", "-u")
        self.git("commit", "-m", "new tests")
        self.invoke(*self.gate, "--tag", "v1.0.0", code=1)


if __name__ == "__main__":
    unittest.main()
