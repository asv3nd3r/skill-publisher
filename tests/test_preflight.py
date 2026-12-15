"""Read-only preflight tests using isolated Git fixtures and a simulated GitHub CLI."""
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch


MODULE = Path(__file__).resolve().parents[1] / ".agents/skills/skill-publisher/scripts/preflight.py"
preflight = runpy.run_path(str(MODULE))["preflight"]
SLUG = "owner/demo"
EMAIL = "123+Owner@users.noreply.github.com"


class OptionalChecks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name)

    def test_export_and_no_implicit_account_lookup(self):
        with patch("subprocess.run") as command:
            report = preflight(self.repo, SLUG)
            self.assertEqual("UNKNOWN", report["source"]["status"])
            self.assertEqual("N/A", report["identity"]["status"])
            self.assertEqual("N/A", report["account"]["status"])
            self.assertEqual("UNKNOWN", preflight(self.repo, SLUG, "owner")["identity"]["status"])
            self.assertEqual("UNKNOWN", preflight(self.repo, SLUG, check_account=True)["account"]["status"])
            command.assert_not_called()

    def test_account_lookup_is_explicit_and_does_not_forward_errors(self):
        for output, status in ((b"Owner\n", "PASS"), (b"other\n", "FAIL"), (b"private@example.org", "UNKNOWN")):
            with patch("subprocess.run", return_value=subprocess.CompletedProcess([], 0, output)) as command:
                result = preflight(self.repo, SLUG, "owner", check_account=True)
                self.assertEqual(status, result["account"]["status"])
                self.assertEqual(["gh", "api", "user", "--hostname", "github.com", "--jq", ".login"],
                                 command.call_args.args[0])
                self.assertNotIn("@", json.dumps(result))
        error = subprocess.CalledProcessError(1, ["gh"], stderr=b"private token")
        with patch("subprocess.run", side_effect=error):
            account = preflight(self.repo, SLUG, "owner", check_account=True)["account"]
            self.assertEqual("UNKNOWN", account["status"])
            self.assertNotIn("private", json.dumps(account))


@unittest.skipUnless(shutil.which("git"), "Git not installed")
class SourceChecks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="git source ")
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name)
        env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
        context = patch.dict(os.environ, dict(env, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1"),
                             clear=True)
        context.start()
        self.addCleanup(context.stop)
        self.git("init", "--template=", "-q")
        self.git("config", "user.name", "Another display name")
        self.git("config", "user.email", EMAIL)
        self.git("config", "core.autocrlf", "false")

    def git(self, *args):
        return subprocess.run(["git", *args], cwd=self.repo, check=True, capture_output=True,
                              timeout=15).stdout.decode().strip()

    def write(self, path, data=b"example\n"):
        item = self.repo / path
        item.parent.mkdir(parents=True, exist_ok=True)
        item.write_bytes(data)

    def commit(self):
        self.write("SKILL.md")
        self.write("README.md")
        self.write("tests/fixture.txt")
        self.write(".gitignore", b"evals/\nignored.bin\n")
        self.git("add", ".")
        self.git("commit", "-qm", "baseline")
        return self.git("rev-parse", "HEAD")

    def test_no_head_then_verified_source_with_independent_optional_identity(self):
        self.assertEqual("UNKNOWN", preflight(self.repo, SLUG)["source"]["status"])
        head = self.commit()
        self.write("ignored.bin")
        self.assertEqual("N/A", preflight(self.repo, SLUG)["identity"]["status"])
        report = preflight(self.repo, SLUG, "owner")
        self.assertEqual(head, report["source"]["head"])
        self.assertEqual("PASS", report["source"]["status"])
        self.assertEqual("not configured", report["source"]["origin"])
        self.assertEqual("PASS", report["identity"]["status"])
        self.assertEqual("N/A", report["account"]["status"])
        self.assertNotIn("@", json.dumps(report))

    def test_dirty_private_and_public_release_inputs_and_staged_only_edit(self):
        self.commit()
        self.write("README.md", b"staged\n")
        self.git("add", "README.md")
        self.write("README.md")
        (self.repo / "tests/fixture.txt").unlink()
        extras = ["CHANGELOG.md", "tests/test.py", ".github/workflows/ci.yml", "evals/ignored.json"]
        for name in extras:
            self.write(name)
        self.git("add", "CHANGELOG.md")
        source = preflight(self.repo, SLUG)["source"]
        self.assertEqual("FAIL", source["status"])
        self.assertEqual(sorted(extras + ["README.md", "tests/fixture.txt"]), source["changed"])
        self.assertNotIn("README.md", source["detail"])

    def test_does_not_execute_repository_helpers_or_refresh_index(self):
        self.commit()
        self.write(".gitattributes", b"* filter=trial diff=trial\n")
        for key in ("core.fsmonitor", "diff.trial.textconv", "filter.trial.clean"):
            self.git("config", key, "touch executed && cat")
        self.write("SKILL.md", b"changed\n")
        index = self.repo / ".git/index"
        original = index.read_bytes()
        result = preflight(self.repo, SLUG, "owner")
        self.assertIn("SKILL.md", result["source"]["changed"])
        self.assertFalse((self.repo / "executed").exists())
        self.assertEqual(original, index.read_bytes())

    def test_replaced_directory_is_not_followed(self):
        self.commit()
        (self.repo / "tests").rename(self.repo / ".venv")
        try:
            (self.repo / "tests").symlink_to(self.repo / ".venv", target_is_directory=True)
        except (NotImplementedError, OSError):
            self.skipTest("Directory links unavailable")
        report = preflight(self.repo, SLUG)
        self.assertEqual("FAIL", report["source"]["status"])
        self.assertIn("tests/fixture.txt", report["source"]["changed"])

    def test_executable_bit_and_line_endings_are_part_of_the_source(self):
        self.commit()
        expected = ["README.md"]
        if os.name != "nt":
            (self.repo / "SKILL.md").chmod(0o755)
            expected.append("SKILL.md")
        self.write("README.md", b"example\r\n")
        self.assertEqual(expected, preflight(self.repo, SLUG)["source"]["changed"])

    def test_origin_fetch_push_and_rewrites(self):
        self.commit()
        self.git("remote", "add", "origin", "git@github.com:Owner/demo.git")
        self.git("remote", "set-url", "--push", "origin", "https://github.com/owner/demo")
        self.assertEqual("PASS", preflight(self.repo, SLUG)["source"]["status"])
        self.assertEqual("matched", preflight(self.repo, SLUG)["source"]["origin"])
        self.assertEqual("FAIL", preflight(self.repo, "owner/other")["source"]["status"])
        self.git("config", "url.https://example.org/.insteadOf", "https://github.com/")
        self.assertEqual("FAIL", preflight(self.repo, SLUG)["source"]["status"])
        self.assertEqual("PASS", preflight(self.repo, None)["source"]["status"])
        self.git("remote", "set-url", "origin", "https://sensitive@github.com.invalid/owner/demo")
        result = preflight(self.repo, SLUG)
        self.assertEqual("FAIL", result["source"]["status"])
        self.assertNotIn("sensitive", json.dumps(result))

    def test_independent_head_and_prospective_identities(self):
        with patch.dict(os.environ, GIT_AUTHOR_EMAIL="other@users.noreply.github.com"):
            self.commit()
        with patch.dict(os.environ, GIT_COMMITTER_EMAIL="42+third@users.noreply.github.com"):
            report = preflight(self.repo, SLUG, "owner")
        self.assertEqual("FAIL", report["identity"]["status"])
        self.assertEqual(dict(head_author="other", head_committer="Owner", author="Owner", committer="third"),
                         report["identity"]["logins"])
        self.assertNotIn("@", json.dumps(report))
        self.assertEqual("N/A", preflight(self.repo, SLUG)["identity"]["status"])

    def test_private_email_never_proves_a_login_or_leaks_into_report(self):
        self.git("config", "user.email", "owner@example.org")
        self.commit()
        with patch.dict(os.environ, GIT_AUTHOR_EMAIL="owner@users.noreply.github.com"):
            identity = preflight(self.repo, SLUG, "owner")["identity"]
        self.assertEqual("UNKNOWN", identity["status"])
        self.assertEqual("owner", identity["logins"]["author"])
        self.assertIsNone(identity["logins"]["head_author"])
        self.assertNotIn("@", json.dumps(identity))


if __name__ == "__main__":
    unittest.main()
