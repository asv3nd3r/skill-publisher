"""Offline package inventory tests, with and without Git metadata."""
import os
from pathlib import Path, PurePosixPath
import runpy
import shutil
import subprocess
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
MODULE = HERE.parent / ".agents/skills/skill-publisher/scripts/inventory.py"
inventory = runpy.run_path(str(MODULE if MODULE.exists() else HERE / "inventory.py"))
BASE = PurePosixPath(".agents/skills/demo")


class InventoryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="skill inventory ")
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name)
        self.skill = self.repo / BASE
        self.skill.mkdir(parents=True)

    def audit(self, payload, base=BASE):
        report = dict(recommendations=[], blockers=[])
        inventory["inspect_inventory"](self.repo, base, payload, report)
        self.assertEqual([], report["blockers"])
        return report

    def git(self, *args):
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
        subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.org", *args],
                       capture_output=True, cwd=self.repo, env=env, check=True, timeout=15)

    def test_literal_reachability_and_orphans(self):
        report = self.audit({
            "SKILL.md": b"Run `python scripts/main.py x`. See [one](references/a%20b.md#one).",
            "scripts/main.py": b"import os, helper\nfrom inventory import audit\nraise SystemExit()",
            "scripts/helper.py": b"from . import lib",
            "scripts/lib.py": b"pass",
            "scripts/inventory.py": b"raise RuntimeError('never import me')",
            "scripts/draft.txt": b"See scripts/draft.txt",
            "references/a b.md": b"[image](../assets/guide.png)",
            "references/orphan.md": b"[loop](loop.md)",
            "references/loop.md": b"[loop](orphan.md)",
            "assets/guide.png": b"\x00",
            "assets/icon.svg": b"svg",
            "agents/openai.yaml": b"icon: ./assets/icon.svg",
            "LICENSE": b"sample",
        })
        self.assertEqual(report["inventory"]["unreferenced"],
                         ["references/loop.md", "references/orphan.md", "scripts/draft.txt"])
        self.assertFalse(report["strict_issues"])
        self.assertEqual(report["inventory"]["git_status"], "no repository")

    def test_context_counts_and_skips_binary_references(self):
        payload = {"SKILL.md": "Résumé 👋".encode(), "references/a.md": "а1234".encode(),
                   "references/b.txt": b"abc", "references/not-utf8": b"\xff", "references/a.bin": b"\0x"}
        report = self.audit(payload)
        context = report["context"]
        self.assertEqual(context["skill"], dict(bytes=13, chars=8, estimated_tokens=2))
        self.assertEqual(context["references_total"], dict(bytes=9, chars=8, estimated_tokens=3))
        self.assertEqual(context["skipped"], ["references/a.bin", "references/not-utf8"])
        self.assertIn("Rough estimate", "\n".join(inventory["inventory_lines"](report)))
        self.assertEqual([], inventory["inventory_lines"]({}))

    @unittest.skipUnless(shutil.which("git"), "Git not installed")
    def test_no_head_then_ignored_untracked_added_and_changed(self):
        self.git("init", "-q", "--template=")
        (self.repo / ".gitattributes").write_bytes(b"* text=auto eol=lf\n")
        (self.repo / "LICENSE").write_bytes(b"license\n")
        (self.skill / "LICENSE").write_bytes(b"license\n")
        skill = b"scripts/first.py scripts/next.py assets/local.md `assets/new file.md`\n"
        (self.skill / "SKILL.md").write_bytes(skill)
        payload = {"SKILL.md": skill, "LICENSE": b"license\n"}
        first = self.audit(payload)
        self.assertEqual(first["inventory"]["git_status"], "no HEAD")
        self.assertEqual(len(first["inventory"]["untracked"]), 3)
        self.assertFalse(first["strict_issues"])
        self.git("add", ".")
        self.git("commit", "-qm", "initial")
        (self.repo / ".gitignore").write_bytes(b"local.md\n")
        (self.skill / "scripts").mkdir()
        (self.skill / "assets").mkdir()
        for name in ["scripts/first.py", "scripts/next.py", "assets/local.md", "assets/new file.md"]:
            (self.skill / name).write_bytes(b"new\n")
            payload[name] = b"new\n"
        self.git("add", str(BASE / "scripts/first.py"))
        payload["SKILL.md"] += b"modified\n"
        (self.skill / "SKILL.md").write_bytes(payload["SKILL.md"])
        (self.repo / ".gitattributes").write_bytes(b"*.md filter=demo\n")
        self.git("config", "filter.demo.clean", "touch filter-ran && cat")
        self.git("config", "core.fsmonitor", "touch monitor-ran")
        report = self.audit(payload)
        info = report["inventory"]
        self.assertEqual(info["git_status"], "checked")
        self.assertEqual(info["changed"], [str(BASE / "SKILL.md")])
        self.assertEqual(info["ignored"], [str(BASE / "assets/local.md")])
        self.assertEqual(info["added"], [str(BASE / "scripts/first.py")])
        self.assertEqual(info["untracked"], [str(BASE / "assets/new file.md"), str(BASE / "scripts/next.py")])
        self.assertEqual(len(report["strict_issues"]), 4)
        self.assertFalse((self.repo / "filter-ran").exists())
        self.assertFalse((self.repo / "monitor-ran").exists())

    @unittest.skipUnless(shutil.which("git"), "Git not installed")
    def test_staged_and_unstaged_deletions_in_nested_layout(self):
        self.git("init", "-q", "--template=")
        (self.skill / "assets").mkdir()
        (self.skill / "SKILL.md").write_bytes(b"Instructions\n")
        (self.skill / "assets/old.txt").write_bytes(b"old\n")
        (self.skill / "LICENSE").write_bytes(b"same\n")
        (self.repo / "LICENSE").write_bytes(b"same\n")
        (self.repo / "README.md").write_bytes(b"README\n")
        self.git("add", ".")
        self.git("commit", "-qm", "initial")
        (self.repo / "LICENSE").unlink()
        (self.repo / "README.md").unlink()
        (self.skill / "assets/old.txt").unlink()
        self.git("add", "-u", "--", str(BASE))
        report = self.audit({"SKILL.md": b"Instructions\n", "LICENSE": b"same\n"})
        self.assertEqual([str(BASE / "assets/old.txt"), "LICENSE"], report["inventory"]["deleted"])
        self.assertEqual(len(report["strict_issues"]), 1)

    @unittest.skipUnless(shutil.which("git"), "Git not installed")
    def test_root_removal_scope_and_unicode_names(self):
        self.git("init", "-q", "--template=")
        for name in ("SKILL.md", "NOTICE.txt", "scripts/run.py", "docs/guide.md", "README.md",
                     "tests/test.py", "assets/cafe\u0301.txt", "docs/LICENSE"):
            path = self.repo / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"data\n")
        self.git("add", ".")
        self.git("commit", "-qm", "initial")
        for name in ("NOTICE.txt", "scripts/run.py", "docs/guide.md", "README.md", "tests/test.py", "docs/LICENSE"):
            (self.repo / name).unlink()
        self.git("add", "-u", "--", "NOTICE.txt")
        report = self.audit({"SKILL.md": b"data\n", "assets/cafe\u0301.txt": b"data\n"}, PurePosixPath("."))
        self.assertEqual(["NOTICE.txt", "scripts/run.py"], report["inventory"]["deleted"])
        self.assertEqual([], report["inventory"]["untracked"])

    @unittest.skipUnless(shutil.which("git"), "Git not installed")
    def test_lf_checkout_and_crlf_advisory_at_repository_root(self):
        self.git("init", "-q", "--template=")
        self.git("config", "core.autocrlf", "true")
        (self.repo / ".gitattributes").write_bytes(b"* text=auto eol=lf\n")
        entry = self.repo / "SKILL.md"
        entry.write_bytes(b"hello\n")
        self.git("add", ".")
        self.git("commit", "-qm", "initial")
        self.git("checkout-index", "-f", "--", "SKILL.md")
        self.assertEqual(entry.read_bytes(), b"hello\n")
        clean = self.audit({"SKILL.md": entry.read_bytes()}, PurePosixPath("."))
        self.assertEqual(clean["inventory"]["line_endings"], [])
        self.assertEqual(clean["strict_issues"], [])
        entry.write_bytes(b"hello\r\n")
        crlf = self.audit({"SKILL.md": entry.read_bytes()}, PurePosixPath("."))
        self.assertEqual(crlf["inventory"]["line_endings"], ["SKILL.md"])
        self.assertEqual(crlf["strict_issues"], [])
