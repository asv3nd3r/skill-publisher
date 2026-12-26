"""Offline behavior checks. All writes go to temporary projects."""
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import shutil
import stat
import subprocess
import sys
import tempfile
import textwrap
import unittest
import warnings
import zipfile

ROOT = Path(__file__).resolve().parents[1]
ENTRY = Path(".agents/skills/skill-publisher")
CLI = ROOT / ENTRY / "scripts/publish.py"


class PublishTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="skill publisher ")
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.repo = self.home / "café source"
        self.skill = self.repo / ".agents/skills/demo"
        self.skill.mkdir(parents=True)
        self.entry = self.skill / "SKILL.md"
        self.entry.write_text("---\nname: demo\ndescription: Review a local sample.\n---\nReport findings.\n")
        self.license = self.repo / "LICENSE"
        self.license.write_bytes(b"Sample license\n")
        self.out = self.home / "release copy"

    def invoke(self, *args, code=0, cli=CLI, markdown=False):
        command = [sys.executable, "-I", str(cli), *map(str, args)]
        if not markdown:
            command.append("--json")
        result = subprocess.run(command, cwd=self.home, capture_output=True, timeout=30)
        self.assertEqual(result.returncode, code, result.stderr + result.stdout)
        if code != 2:
            return result.stdout.decode("utf-8") if markdown else json.loads(result.stdout)

    def prepare(self, code=0, out=None):
        return self.invoke("prepare", self.repo, "--out", out or self.out, "--version", "v1.0.0",
                           "--repo", "demo/skill", code=code)

    def test_nested_eval_resource_roundtrip(self):
        (self.skill / "evals").mkdir()
        (self.skill / "evals/cases.json").write_text('[{"query":"test","should_trigger":true}]')
        (self.skill / "scripts").mkdir()
        (self.skill / "scripts/check.py").write_text(
            "from pathlib import Path\nimport json\np = Path('.') / 'evals' / 'cases.json'\n"
            "print(json.dumps({'cases': len(json.loads(p.read_text()))}))\n")
        report = self.prepare()
        self.assertEqual(report["resource_checks"]["dependencies"]["scripts/check.py"], ["evals/cases.json"])
        self.assertEqual(report["package_status"], "PASS")
        self.assertIn("evals/cases.json", report["files"])
        self.assertTrue(report["policy_issues"])
        args = ("probe", self.repo, "--zip", self.out / "demo.zip", "--script", "scripts/check.py",
                "--sha256", report["verified_zip"]["sha256"])
        self.assertEqual(self.invoke(*args, "--expect", '{"cases":1}')["status"], "PASS")
        self.invoke(*args, "--expect", '{"cases":2}', code=1)
        args += ("--expect", '{"cases":1}')
        self.invoke(*args, "--script", "../other.py", code=1)
        self.invoke(*args, "--sha256", "0"*64, code=1)
        self.entry.write_text(self.entry.read_text()+"Modified")
        self.invoke(*args, code=1)

    def test_eval_safety(self):
        folder = self.skill / "evals"
        folder.mkdir()
        for filename, data in [("cases.py", "print(1)"), ("cases.json","{"), ("cases.json","[]"), ("cases.json",'[{"arbitrary":1}]'),
                               ("cases.json",'{"secret":"ghp_'+"a"*36+'"}')]:
            path = folder / filename
            path.write_text(data)
            self.prepare(code=1)
            path.unlink()

    def test_policy_failure_does_not_imply_bad_package(self):
        report = self.invoke("audit", self.repo, "--gate", code=1)
        self.assertEqual(report["gate"]["checks"]["package"]["status"], "PASS")
        self.assertEqual(report["gate"]["checks"]["policy"]["status"], "FAIL")
        self.assertEqual(report["gate"]["status"], "FAIL")

    def test_script_missing_resource(self):
        (self.skill / "scripts").mkdir()
        (self.skill / "scripts/check.py").write_text("p = (Path(root) / 'assets' / 'missing.json').read_text()")
        report = self.prepare(code=1)
        self.assertIn("assets/missing.json", str(report["blockers"]))
        self.assertEqual(report["package_status"], "FAIL")

    def test_generated_path_not_a_required_input(self):
        (self.skill / "scripts").mkdir()
        (self.skill / "scripts/generate.py").write_text(
            "Path('assets/generated.json').write_text('done')\n"
            "open('assets/another.json', 'w')\n")
        self.assertFalse(self.prepare()["resource_checks"]["dependencies"])

    def test_root_evals_not_distributed(self):
        self.entry.rename(self.repo / "SKILL.md")
        (self.repo / "evals").mkdir()
        (self.repo / "evals/scenarios.json").write_text('[{"input":"x","output":"y"}]')
        self.assertNotIn("evals/scenarios.json", self.prepare()["files"])

    def test_report_privacy_and_readme(self):
        (self.repo / "README.md").write_text(
            "Requires Python 3.10+\n\n```text\nUse this skill to review my project.\n```\n")
        (self.skill / "scripts").mkdir()
        (self.skill / "scripts/report.py").write_text(
            "from difflib import unified_diff\nprint(list(unified_diff(first, second)))")
        report = self.invoke("audit", self.repo)
        self.assertTrue(report["readme_signals"]["requirements"])
        self.assertTrue(report["readme_signals"]["example prompt"])
        self.assertTrue(report["resource_checks"]["privacy_review"])
        self.assertEqual(report["package_status"], "PASS")

    def test_js_preview_validation_is_not_diagnostic_output(self):
        scripts = self.skill / "scripts"
        scripts.mkdir()
        (scripts / "reader.cjs").write_text(
            "function checkedPreview(html) { if (!html) throw Error('missing'); return html; }\n"
            "async function fetchPage() { return checkedPreview(await get()); }\n"
            "if (fragment) checkedPreview(html);\n"
            "const count = 1\ncheckedPreview(html)\n"
            "console.log(JSON.stringify({count}));\n"
            "console.log('checkedPreview(html)'); console.log(`preview(x)`); /* console.log(preview(x)) */")
        self.assertEqual(self.invoke("audit", self.repo)["resource_checks"]["privacy_review"], [])

    def test_js_preview_output_still_warns_without_copying_text(self):
        scripts = self.skill / "scripts"
        scripts.mkdir()
        cases = {
            "direct.js": ("function checkedPreview(x) { return x; }\n"
                          "console.log(checkedPreview('PRIVATE_MARKER'));", 2),
            "nested.cjs": ("console.error(\n  JSON.stringify(\n    makeSnippet(value)));", 3),
            "indirect.mjs": ("const short = renderPreview(value);\nconsole.log(short);", 1),
            "multiline.js": ("const $short =\n  await getPreview\n    (value);\nconsole.warn($short);", 2),
            "template.js": ("console.log(`result: ${preview(x)}`);", 1),
            "diff.js": ("process.stderr.write(context_diff(a, b));", 1),
        }
        for name, (source, _) in cases.items():
            (scripts / name).write_text(source)
        report = self.invoke("audit", self.repo)
        warnings = report["resource_checks"]["privacy_review"]
        self.assertEqual({w["file"]: w["line"] for w in warnings},
                         {"scripts/" + k: v[1] for k, v in cases.items()})
        self.assertNotIn("PRIVATE_MARKER", json.dumps(report))

    def test_js_templates_do_not_hide_or_extend_output_calls(self):
        folder = self.skill / "scripts"
        folder.mkdir()
        cases = {
            "same-name.js": ("const html = checkedPreview(raw); console.log(meta.html);", None),
            "cost.js": ("console.log(`$5 preview(x) ${amount}`);", None),
            "after.js": ("console.error(`${x}`, `y`); const b = `ok`; checkedPreview(h);", None),
            "url.js": ("console.error(`https://t.me/s/${ch}`);\ncheckedPreview(h);", None),
            "mixed.js": ("console.log(`a:${x}`); const s=`b`; checkedPreview(h);", None),
            "near.cjs": ("const a=`1:${x}`;\nconsole.log(checkedPreview(h));\nconst b=`2:${x}`;", 2),
            "dollar.js": (r"console.log(`$20 \` \${preview(x)}`);", None),
            "nested.js": ("console.info(`${use({x: `${\n  preview(x)}`})}`);", 2),
            "interpolated.js": ("const s = `URL ${url} / ${makeSnippet(x)}`; console.log(s);", 1),
            "callback.js": ("go(() => { const n = 1\ncheckedPreview(h)\nconsole.log(n) })", None),
            "chain.js": ("const s = utils\n  .renderPreview(x)\nconsole.log(s)", 2),
        }
        for name, (source, _) in cases.items():
            (folder / name).write_text(source)
        warnings = self.invoke("audit", self.repo)["resource_checks"]["privacy_review"]
        self.assertEqual({w["file"]: w["line"] for w in warnings},
                         {"scripts/" + k: v[1] for k, v in cases.items() if v[1] is not None})

    def test_instructions_only_and_advisory_gaps(self):
        observed = self.invoke("audit", self.repo)
        self.assertEqual(observed["skill_tree_files"], 1)
        self.assertEqual(set(observed["files"]), {"SKILL.md", "LICENSE"})
        self.assertTrue(observed["recommendations"])
        self.assertFalse(observed["workflows"])
        self.assertNotIn("verified_zip", observed)

    def test_legacy_root_filters_repository(self):
        self.entry.rename(self.repo / "SKILL.md")
        (self.repo / "README.md").write_text("Read this")
        (self.repo / ".env").write_text("sample")
        self.assertEqual(set(self.prepare()["files"]), {"SKILL.md", "LICENSE"})

    def test_repeated_build_and_manifest(self):
        (self.repo / "NOTICE").write_bytes(b"Additional terms")
        (self.repo / "CHANGELOG.md").write_text("## [1.0.0]\n\nFirst version.\n## 0.9.0\nEarlier.\n")
        (self.skill / "LICENSE").write_bytes(self.license.read_bytes())
        a = self.prepare()
        b = self.prepare(out=self.home / "repeat")
        self.assertEqual(a["verified_zip"], b["verified_zip"])
        self.assertEqual(a["changes"], "First version.")
        self.assertEqual(a, json.loads((self.out / "audit.json").read_bytes()))
        data = (self.out / "demo.zip").read_bytes()
        self.assertEqual((self.out / "SHA256SUMS").read_bytes(),
                         (hashlib.sha256(data).hexdigest() + "  demo.zip\n").encode())
        self.assertIn("github.com/demo/skill", (self.out / "listing.md").read_text())
        self.assertIn("First version.", (self.out / "release-notes.md").read_text())
        self.assertEqual(set(a["files"]), {"SKILL.md", "LICENSE", "NOTICE"})

    def test_stored_members_have_fixed_metadata(self):
        self.prepare()
        with zipfile.ZipFile(self.out / "demo.zip") as archive:
            self.assertEqual(archive.namelist(), ["demo/LICENSE", "demo/SKILL.md"])
            for member in archive.infolist():
                self.assertEqual(member.compress_type, zipfile.ZIP_STORED)
                self.assertEqual(member.date_time, (1980, 1, 1, 0, 0, 0))
                self.assertEqual(member.create_system, 3)
                self.assertEqual(member.external_attr >> 16, 0o100644)
                self.assertEqual(member.compress_size, member.file_size)

    def test_workflow_comparisons_check_every_build(self):
        for file in (ROOT / ".github/workflows/offline.yml", ROOT / ENTRY / "assets/skill-check.yml"):
            workflow = file.read_text(encoding="utf-8")
            keys = re.findall(r"^ +slot: (\w+)$", workflow, re.MULTILINE)
            self.assertEqual(len(keys), 4 if file.name == "offline.yml" else 3)
            self.assertEqual(len(keys), len(set(keys)))
            self.assertIn("if: always()", workflow)
            program = textwrap.dedent(workflow.rsplit("<<'PYTHON'\n", 1)[1].split("          PYTHON")[0])
            hashes = {slot.upper() + "_SHA": "a" * 64 for slot in keys}

            def run(**overrides):
                env = {k: v for k, v in os.environ.items() if k.upper() in ("PATH", "SYSTEMROOT")}
                env.update({"BUILD_RESULT": "success", **hashes, **overrides})
                return subprocess.run([sys.executable, "-IB", "-"], input=program, text=True,
                                      capture_output=True, env=env, timeout=10)

            self.assertEqual(run().returncode, 0)
            for state in ("failure", "skipped", "cancelled"):
                self.assertNotEqual(run(BUILD_RESULT=state).returncode, 0)
            for name in hashes:
                for value in ("", "invalid", "b" * 64):
                    failed = run(**{name: value})
                    self.assertNotEqual(failed.returncode, 0)
                    self.assertIn(name, failed.stderr)

    def test_previous_deflated_release_still_matches(self):
        self.prepare()
        path = self.home / "previous.zip"
        with zipfile.ZipFile(self.out / "demo.zip") as archive, zipfile.ZipFile(
            path, "w", compression=zipfile.ZIP_DEFLATED
        ) as previous:
            for name in archive.namelist():
                previous.writestr(name, archive.read(name))
        report = self.invoke("audit", self.repo, "--published-zip", path)
        self.assertEqual(report["comparisons"]["published_vs_package"]["status"], "match")

    def test_asset_name_is_independent_of_folder(self):
        (self.repo / "README.md").write_text(
            "[Download](https://github.com/org/demo-skill/releases/latest/download/demo-skill.zip)\n"
            "**Requirements** See [guide](guide.md).")
        result = self.prepare()
        self.assertEqual(result["asset"], "demo-skill.zip")
        with zipfile.ZipFile(self.out / "demo-skill.zip") as z:
            self.assertIn("demo/SKILL.md", z.namelist())
        self.assertIn("demo-skill.zip", (self.out / "SHA256SUMS").read_text())
        self.assertNotIn("](guide.md)", (self.out / "audit.md").read_text(encoding="utf-8"))

    def test_override_and_validate_asset(self):
        for asset in ("../bad.zip", "CON.zip", "nested/bad.zip", "bad.txt"):
            self.invoke("prepare", self.repo, "--version", "1.0.0", "--out", self.out,
                        "--asset", asset, code=2)
        self.invoke("prepare", self.repo, "--version", "1.0.0", "--out", self.out,
                    "--asset", "custom.zip")
        self.assertTrue((self.out / "custom.zip").exists())

    def test_reject_output_inside_or_existing(self):
        self.prepare(code=2, out=self.repo / "dist")
        self.assertFalse((self.repo / "dist").exists())
        self.out.mkdir()
        sentinel = self.out / "demo.zip"
        sentinel.write_bytes(b"keep")
        self.prepare(code=2)
        self.assertEqual(sentinel.read_bytes(), b"keep")

    def test_missing_and_conflicting_license(self):
        self.license.unlink()
        self.prepare(code=1)
        self.license.write_text("a")
        (self.skill / "LICENSE").write_text("b")
        self.prepare(code=1)
        self.assertFalse(self.out.exists())

    def test_invalid_instructions(self):
        for header in ("", "name: demo", "name: other\ndescription: Hi", "name: demo\ndescription: []",
                       "name: demo\nname: demo\ndescription: Hello", "name: demo\ndescription: [TODO: fill]"):
            with self.subTest(header=header):
                self.entry.write_text("---\n" + header + "\n---\nBody")
                self.prepare(code=1)
        self.assertFalse(self.out.exists())

    def test_multiple_entries(self):
        shutil.copyfile(self.entry, self.repo / "SKILL.md")
        self.assertEqual(len(self.prepare(code=1)["entries"]), 2)

    def test_broken_reference_and_script(self):
        self.entry.write_text(self.entry.read_text() + "[Guide](references/missing.md) and `scripts/task.py`")
        self.assertEqual(len(self.prepare(code=1)["blockers"]), 2)

    def test_exclude_private_and_development_files(self):
        portable = runpy.run_path(str(CLI))["portable"]
        self.assertFalse(portable(("assets", "CON.txt")))
        for path in ("scripts/.env", "assets/private.key", "tests/input.json",
                     "scripts/__pycache__/stuff.pyc", "scripts/node_modules/lib/cli.js", "extra.dat"):
            with self.subTest(path=path):
                f = self.skill / path
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_bytes(b"sample")
                self.prepare(code=1)
                if "/" in path:
                    shutil.rmtree(self.skill / path.split("/")[0])
                else:
                    f.unlink()
        self.assertFalse(self.out.exists())

    def test_no_code_execution(self):
        (self.skill / "scripts").mkdir()
        (self.skill / "scripts/task.py").write_text("import pathlib\npathlib.Path('executed').touch()")
        (self.repo / "tests").mkdir()
        (self.repo / "tests/test.py").write_text("raise Exception('not authorized')")
        self.assertIn("pathlib", self.prepare()["import_hints"])
        self.assertFalse((self.home / "executed").exists())

    def test_no_secret_echo(self):
        sample = "ghp_" + "x" * 36
        self.entry.write_text(self.entry.read_text().replace("a local sample", sample))
        self.assertNotIn(sample, str(self.prepare(code=1)))

    def test_no_link_following(self):
        try:
            (self.skill / "assets").symlink_to(self.home, target_is_directory=True)
        except OSError:
            self.skipTest("symlink creation unavailable")
        self.prepare(code=1)
        self.assertFalse(self.out.exists())

    def test_changed_source(self):
        self.prepare()
        self.entry.write_bytes(self.entry.read_bytes() + b"revision")
        result = self.invoke("audit", self.repo, "--zip", self.out / "demo.zip", code=1)
        self.assertNotIn("verified_zip", result)

    def test_reject_unsafe_zip(self):
        original = {"demo/SKILL.md": self.entry.read_bytes(), "demo/LICENSE": self.license.read_bytes()}
        for path in ("../escape", "other/SKILL.md", "demo/LICENSE", "demo/extra", "link", "missing"):
            archive = self.home / "bad.zip"
            with warnings.catch_warnings(), zipfile.ZipFile(archive, "w") as z:
                warnings.simplefilter("ignore", UserWarning)
                for k,v in original.items():
                    if path == "missing" and k.endswith("LICENSE"):
                        continue
                    info = zipfile.ZipInfo(k)
                    if path == "link":
                        info.external_attr = (stat.S_IFLNK | 0o777) << 16
                    z.writestr(info, v)
                if path not in ("missing", "link"):
                    z.writestr(path, b"unexpected")
            self.invoke("audit", self.repo, "--zip", archive, code=1)
        self.assertFalse((self.home / "escape").exists())

    def test_installed_folder_and_release_use_distinct_baselines(self):
        self.prepare()
        fresh = self.home / "demo"
        shutil.copytree(self.skill, fresh)
        result = self.invoke("audit", self.repo, "--installed", fresh, "--published-zip", self.out / "demo.zip")
        checks = result["comparisons"]
        self.assertEqual(checks["installed_vs_folder"]["status"], "match")
        self.assertEqual(checks["published_vs_package"]["status"], "match")
        self.assertEqual(checks["installed_vs_published"]["missing"], ["LICENSE"])
        self.assertEqual(result["checks"]["skills"]["status"], "not run")
        (fresh / "SKILL.md").write_bytes(b"edited")
        (fresh / "README.md").write_bytes(b"extra")
        result = self.invoke("audit", self.repo, "--installed", fresh)
        diff = result["comparisons"]["installed_vs_folder"]
        self.assertEqual(diff["changed"], ["SKILL.md"])
        self.assertEqual(diff["extra"], ["README.md"])
        self.assertEqual((fresh / "SKILL.md").read_bytes(), b"edited")

    def test_previous_release_difference_is_advisory(self):
        self.prepare()
        archive = self.out / "demo.zip"
        self.entry.write_bytes(self.entry.read_bytes() + b"local revision")
        observed = self.invoke("audit", self.repo, "--published-zip", archive)
        self.assertEqual(observed["comparisons"]["published_vs_package"]["changed"], ["SKILL.md"])
        self.invoke("audit", self.repo, "--zip", archive, code=1)

    def test_manifest_verification_and_tampering(self):
        (self.repo / "CHANGELOG.md").write_text("## 1.0.0\nNew\n")
        self.prepare()
        manifest = self.out / "MANIFEST.json"
        args = ["audit", self.repo, "--zip", self.out / "demo.zip", "--manifest", manifest,
                "--repo", "demo/skill"]
        self.assertTrue(self.invoke(*args)["manifest_verified"])
        original = json.loads(manifest.read_bytes())
        for key, value in (("version", "0.1.0"), ("name", "wrong"), ("sha256", "0" * 64), ("files", {})):
            manifest.write_text(json.dumps(dict(original, **{key: value})))
            self.invoke(*args, code=1)
        self.invoke("audit", self.repo, "--manifest", manifest, code=2)

    def test_version_order(self):
        (self.repo / "CHANGELOG.md").write_text("## 1.0.0-rc.10\nCandidate\n")
        self.invoke("prepare", self.repo, "--out", self.out, "--version", "1.0.0-rc.2", code=1)
        self.invoke("prepare", self.repo, "--out", self.out, "--version", "1.00.0", code=2)
        self.prepare()
        self.assertEqual(json.loads((self.out / "MANIFEST.json").read_bytes())["version"], "1.0.0")

    def test_distribution_metadata(self):
        self.entry.write_text(self.entry.read_text().replace("name: demo", "name: demo\nlicense: MIT"))
        (self.repo / "README.md").write_text("npx skills add org/demo-skill\n"
            "[ZIP](https://github.com/org/demo-skill/releases/latest/download/demo-skill.zip)")
        report = self.invoke("audit", self.repo)
        self.assertEqual(report["license"], "MIT")
        self.assertEqual(report["asset"], "demo-skill.zip")
        self.assertEqual(report["repository"], "org/demo-skill")
        self.assertIn("LICENSE", report["comparisons"]["folder_vs_package"]["missing"])

    @unittest.skipUnless(shutil.which("git"), "requires Git")
    def test_tag_before_license_and_independent_local_edits(self):
        def git(*args):
            subprocess.run(["git", "-C", str(self.repo), "-c", "user.name=Test",
                            "-c", "user.email=test@example.invalid", "-c", "commit.gpgsign=false",
                            "-c", "tag.gpgsign=false", "-c", "core.hooksPath=disabled", *args],
                           capture_output=True, check=True)
        git("init")
        git("add", "-f", ".agents")
        git("commit", "-m", "first")
        git("tag", "v0.1.0")
        original = subprocess.check_output(["git", "-C", str(self.repo), "show",
                                            "v0.1.0:.agents/skills/demo/SKILL.md"])
        archive = self.home / "demo.zip"
        with zipfile.ZipFile(archive, "w") as z:
            z.writestr("demo/SKILL.md", original)
        self.entry.write_bytes(original)
        args = ["audit", self.repo, "--published-zip", archive, "--tag", "v0.1.0"]
        compared = self.invoke(*args)["comparisons"]
        self.assertEqual(compared["published_vs_tag"]["status"], "match")
        self.assertEqual(compared["published_vs_package"]["missing"], ["LICENSE"])
        self.entry.write_bytes(original + b"edit")
        self.assertEqual(self.invoke(*args)["comparisons"]["package_vs_tag"]["changed"], ["SKILL.md"])
        self.assertEqual(self.invoke("audit", self.repo, "--tag", "v9.9.9")["tag"]["status"], "unverified")

    def test_public_download_verifies_digest_and_filename(self):
        from unittest.mock import patch
        fetch = runpy.run_path(str(CLI))["latest_release"]
        asset = {"name": "demo.zip", "digest": "sha256:" + hashlib.sha256(b"bytes").hexdigest()}
        meta = json.dumps({"tag_name": "v1.0.0", "assets": [asset]}).encode()
        with patch.dict(fetch.__globals__, {"download": lambda url, limit: meta if "api.github.com" in url else b"bytes"}):
            self.assertEqual(fetch("org/repo", "demo.zip"), (b"bytes", "v1.0.0", True))
            self.assertRaises(ValueError, fetch, "org/repo", "other.zip")
        with patch.dict(fetch.__globals__, {"download": lambda url, limit: meta if "api.github.com" in url else b"wrong"}):
            self.assertRaises(ValueError, fetch, "org/repo", "demo.zip")
        self.invoke("audit", self.repo, "--latest", code=2)
        self.invoke("audit", self.repo, "--latest", "--repo", "../bad", code=2)

    def test_optional_cli_unavailable(self):
        observed = self.invoke("audit", self.repo, "--skills-cli", self.home / "missing")
        self.assertEqual(observed["checks"]["skills"]["status"], "unavailable")

    @unittest.skipUnless(shutil.which("node"), "requires Node.js")
    def test_install_uses_isolated_projects_and_detects_loss(self):
        fake = self.home / "test cli.mjs"
        fake.write_text("""
import fs from 'node:fs'
import path from 'node:path'
const args = process.argv.slice(2)
if (args[0] === '--version') { console.log('test'); process.exit(0) }
const client = args[args.indexOf('-a') + 1]
if (!args.includes('--copy') || !args.includes('-y') || fs.readdirSync('.').length) process.exit(3)
const base = client === 'claude-code' ? '.claude' : '.agents'
const dest = path.resolve(base, 'skills', 'demo')
const entry = path.join(dest, 'SKILL.md')
fs.mkdirSync(dest, { recursive: true })
fs.copyFileSync(path.join(args[1], '.agents', 'skills', 'demo', 'SKILL.md'), entry)
if (client === 'antigravity') fs.writeFileSync(entry, 'changed')
""")
        report = self.invoke("audit", self.repo, "--skills-cli", fake, code=1)
        cli = report["checks"]["skills"]
        for client in ("Codex", "Claude Code"):
            self.assertEqual(cli["clients"][client]["status"], "match", cli)
        self.assertEqual(cli["clients"]["Antigravity"]["changed"], ["SKILL.md"])
        self.assertEqual(cli["status"], "failed")
        self.assertFalse((self.repo / ".claude").exists())


    def test_missing_changelog_needs_version_evidence(self):
        self.prepare()
        args = ["audit", self.repo, "--repo", "demo/skill", "--manifest", self.out / "MANIFEST.json",
                "--zip", self.out / "demo.zip"]
        self.assertIn("--expect-version", self.invoke(*args, code=1)["blockers"][0])
        self.assertTrue(self.invoke(*args, "--expect-version", "1.0.0")["manifest_verified"])

    def test_preserve_existing_installation(self):
        installed = self.home / "copy"
        shutil.copytree(self.skill, installed)
        self.invoke("prepare", self.repo, "--version", "1.0.0", "--out", installed / "new",
                    "--installed", installed, code=2)
        self.assertFalse((installed / "new").exists())


    def profile(self):
        (self.repo / "README.md").write_text("npx skills add demo/demo\n")
        (self.repo / "CHANGELOG.md").write_text("## 1.0.0\nFirst release\n")
        (self.repo / "tests").mkdir()
        (self.repo / "tests/test.py").write_text("assert True\n")
        workflow = self.repo / ".github/workflows/check.yml"
        workflow.parent.mkdir(parents=True)
        workflow.write_text("on: push\njobs:\n  check:\n    runs-on: ubuntu-latest\n    steps:\n      - run: python tests/test.py\n")
        return ["prepare", self.repo, "--out", self.out, "--version", "1.0.0", "--strict"]

    def git(self, *args):
        return subprocess.run(["git", "-C", str(self.repo), "-c", "user.name=Test",
                               "-c", "user.email=test@example.invalid", "-c", "commit.gpgsign=false",
                               "-c", "tag.gpgsign=false", "-c", "core.autocrlf=false",
                               "-c", "core.hooksPath=disabled", *args], capture_output=True, check=True)

    def tagged(self):
        args = self.profile()
        self.git("init", "--template=")
        self.git("add", "-f", ".")
        self.git("commit", "-m", "release")
        self.git("tag", "v1.0.0")
        return args

    def test_strict_profile_and_unavailable_checks(self):
        self.assertEqual(len(self.invoke("audit", self.repo, "--strict", code=1)["strict_issues"]), 3)
        args = self.profile()
        self.assertEqual(self.invoke("audit", self.repo, "--strict")["checks"]["skills"]["status"], "not run")
        result = self.invoke(*args, "--skills-cli", self.home / "missing", code=1)
        self.assertEqual(result["checks"]["skills"]["status"], "unavailable")
        self.assertIn("unavailable", result["blockers"][0])
        self.assertFalse(self.out.exists())
        self.invoke(*args, "--tag", "v0.9.0", code=1)
        self.assertFalse(self.out.exists())

    def test_public_install_and_rebuild_require_explicit_inputs(self):
        for flags in ([], ["--tag", "v1", "--check-install"], ["--repo", "org/demo", "--check-install"],
                      ["--repo", "org/demo", "--tag", "v1"], ["--repo", "-x/demo", "--latest", "--npx"]):
            self.invoke("audit", self.repo, "--public-install", *flags, code=2)
        self.invoke(*self.profile(), "--rebuild", code=2)

    def test_strict_blocks_drafts_and_placeholders_before_writing(self):
        args = self.profile()
        (self.repo / "README.md").write_text("npx skills add your-org/your-repo\n")
        (self.skill / "scripts").mkdir()
        (self.skill / "scripts/draft.txt").write_text("temporary\n")
        advisory = self.invoke("audit", self.repo)
        self.assertEqual(advisory["inventory"]["unreferenced"], ["scripts/draft.txt"])
        self.assertTrue(advisory["readme_placeholders"])
        self.assertEqual(self.invoke(*args, code=1)["blockers"], advisory["strict_issues"])
        self.assertFalse(self.out.exists())

    def test_unknown_field_only_blocks_strict(self):
        args = self.profile()
        self.entry.write_text(self.entry.read_text().replace("name: demo", "name: demo\ncontext: fork"))
        self.assertEqual(len(self.invoke("audit", self.repo)["strict_issues"]), 1)
        self.invoke(*args, code=1)

    def test_strict_checks_candidate_name_and_manifest_types(self):
        self.invoke(*self.profile())
        manifest = self.out / "MANIFEST.json"
        archive = self.out / "demo.zip"
        wrong = self.out / "wrong.zip"
        shutil.copyfile(archive, wrong)
        args = ["audit", self.repo, "--manifest", manifest, "--strict", "--zip"]
        self.invoke(*args, archive)
        self.assertIn("filename", self.invoke(*args, wrong, code=1)["blockers"][0])
        original = json.loads(manifest.read_bytes())
        for bad in (json.dumps(dict(original, schema=True)), json.dumps(dict(original, schema=1.0)),
                    '{"schema": 1, "schema": 1}', '{"broken":'):
            manifest.write_text(bad)
            self.assertFalse(self.invoke(*args, archive, code=1).get("manifest_verified"))

    def test_versioned_changelog_required_in_order(self):
        args = self.profile()
        for text in ("## 1.0.0\n\n", "## 1.0.1\nNew\n", "## 1.0.0\nNew\n## 1.2.0\nLater\n",
                     "## 1.0.0\nNew\n## 1.0.0\nDuplicate\n"):
            (self.repo / "CHANGELOG.md").write_text(text)
            self.invoke(*args, code=1)
        self.assertFalse(self.out.exists())

    @unittest.skipUnless(shutil.which("git"), "requires Git")
    def test_automatic_tag_collision_and_rebuild(self):
        args = self.tagged()
        self.assertEqual(self.invoke(*args, code=1)["existing_version_tags"], ["v1.0.0"])
        self.assertFalse(self.out.exists())
        result = self.invoke(*args, "--tag", "v1.0.0", "--rebuild")
        self.assertEqual(result["comparisons"]["package_vs_tag"]["status"], "match")
        args[3] = self.home / "altered"
        self.entry.write_bytes(self.entry.read_bytes() + b"Extra\n")
        report = self.invoke(*args[:-1], "--tag", "v1.0.0", "--rebuild", code=1)
        self.assertIn("rebuild", report["blockers"][0])
        self.assertFalse(args[3].exists())

    @unittest.skipUnless(shutil.which("git"), "requires Git")
    def test_strict_compares_highest_local_version_tag(self):
        args = self.profile()
        self.git("init", "--template=")
        self.git("add", "-f", ".")
        self.git("commit", "-m", "newer")
        self.git("tag", "v1.0.1-rc.2")
        self.git("tag", "v1.0.1-rc.10")
        self.git("tag", "unrelated")
        result = self.invoke(*args, code=1)
        self.assertEqual(result["highest_local_version"], "1.0.1-rc.10")
        self.assertFalse(self.out.exists())

    @unittest.skipUnless(shutil.which("git"), "requires Git")
    def test_strict_historical_zip_checks_its_own_tag(self):
        self.tagged()
        archive = self.home / "demo.zip"
        self.prepare()
        shutil.copyfile(self.out / "demo.zip", archive)
        self.entry.write_bytes(self.entry.read_bytes() + b"Revision\n")
        self.git("add", "-u")
        self.git("commit", "-m", "change")
        args = ["audit", self.repo, "--published-zip", archive, "--tag", "v1.0.0"]
        report = self.invoke(*args, "--strict")
        self.assertEqual(report["comparisons"]["published_vs_package"]["status"], "different")
        with zipfile.ZipFile(archive, "w") as z:
            z.writestr("demo/SKILL.md", "wrong")
        self.invoke(*args)
        self.assertIn("does not match", self.invoke(*args, "--strict", code=1)["blockers"][0])

    def test_both_valid_install_layouts_and_drift(self):
        self.profile()
        installation = self.home / "demo"
        shutil.copytree(self.skill, installation)
        args = ["audit", self.repo, "--installed", installation, "--strict"]
        self.invoke(*args)
        shutil.copyfile(self.license, installation / "LICENSE")
        report = self.invoke(*args)
        self.assertFalse(any("Preserve local edits" in line for line in report["recommendations"]))
        (installation / "SKILL.md").write_bytes(b"changed")
        self.assertEqual(self.invoke(*args)["comparisons"]["installed_vs_folder"]["status"], "different")
        self.invoke(*args, "--require-installed-match", code=1)


    def test_explicit_relative_commands(self):
        scripts = self.skill / 'scripts'
        scripts.mkdir()
        for command, path in ((r"py -3 .\scripts\check.py", 'check.py'),
                              ("python3 ./scripts/check.py", 'check.py'),
                              ('python3 "./scripts/my script.py"', 'my script.py')):
            with self.subTest(command=command):
                self.entry.write_text("---\nname: demo\ndescription: Review a file.\n---\nRun `" + command + "`.\n")
                self.invoke("audit", self.repo, code=1)
                (scripts / path).write_text("print(1)\n")
                found = self.invoke("audit", self.repo)
                self.assertEqual(found["inventory"]["unreferenced"], [])
                (scripts / path).rename(self.home / (command.split()[0] + path))

    def test_ambiguous_repository(self):
        readme = self.repo / 'README.md'
        readme.write_text("npx skills add demo/demo\nnpx skills add bogus/other\n")
        self.assertTrue(self.invoke('audit', self.repo)['repository_conflict'])
        readme.write_text("npx skills add demo/demo\nnpx skills add DEMO/Demo\n")
        self.assertFalse(self.invoke('audit', self.repo)['repository_conflict'])
        readme.write_text("[ZIP](https://github.com/demo/demo/releases/latest/download/demo.zip)\n"
                          "[ZIP](https://github.com/bogus/other/releases/latest/download/demo.zip)\n")
        self.assertTrue(self.invoke('audit', self.repo)['repository_conflict'])

    def test_comment_only_body(self):
        self.entry.write_text("---\nname: demo\ndescription: Review a file.\n---\n<!-- Instructions\n here -->\n")
        self.invoke('audit', self.repo, code=1)

    def test_non_utf8_entry_keeps_a_structured_diagnostic(self):
        self.entry.write_bytes(b"\xffinvalid")
        result = self.invoke("audit", self.repo, "--strict", code=1)
        self.assertIn("UTF-8", result["blockers"][0])

    def test_script_arguments_are_not_part_of_the_path(self):
        self.profile()
        (self.skill / "scripts").mkdir()
        (self.skill / "scripts/run.sh").write_bytes(b"echo ok\n")
        self.entry.write_text(self.entry.read_text() + "Run `scripts/run.sh sample.csv`.\n")
        self.invoke("audit", self.repo, "--strict")
        (self.skill / "agents").mkdir()
        (self.skill / "agents/draft.txt").write_bytes(b"pending\n")
        result = self.invoke("audit", self.repo, "--strict")
        self.assertEqual(result["inventory"]["unreferenced"], ["agents/draft.txt"])

    def test_vendored_workflow_helper_is_standalone(self):
        self.profile()
        publisher = self.repo / ".github/skill-publisher"
        shutil.copytree(CLI.parent, publisher / "scripts")
        shutil.copyfile(ROOT / ENTRY / "LICENSE", publisher / "LICENSE")
        shutil.copyfile(ROOT / ENTRY / "assets/skill-check.yml", self.repo / ".github/workflows/check.yml")
        cli = publisher / "scripts/publish.py"
        result = self.invoke("audit", self.repo, "--strict", cli=cli)
        self.assertEqual(set(result["files"]), {"SKILL.md", "LICENSE"})
        self.assertFalse((cli.parent / "__pycache__").exists())

    def test_bilingual_policy_is_separate_from_package_integrity(self):
        args = self.profile()
        older = self.invoke("audit", self.repo, "--strict")
        self.assertFalse(older["readme_pair"]["required"])
        self.assertEqual(older["policy_issues"], [])
        self.assertIn("--require-bilingual", str(older["recommendations"]))
        for flags in ((), ("--strict",), ("--gate",)):
            report = self.invoke("audit", self.repo, "--require-bilingual", *flags, code=1)
            self.assertEqual(report["package_status"], "PASS")
            self.assertIn("README.ru.md", str(report["blockers"]))
            self.assertEqual(report["gate"]["checks"]["policy"]["status"], "FAIL")
        self.invoke(*args, "--require-bilingual", code=1)
        self.assertFalse(self.out.exists())

    def bilingual_profile(self, english="", russian=""):
        args = self.profile()
        for name, extra in (("README.md", english), ("README.ru.md", russian)):
            # The fixture supplies its own ZIP link (or deliberately omits it).
            lines = (ROOT / name).read_bytes().splitlines(keepends=True)
            data = b"".join(line for line in lines if b"/releases/latest/download/" not in line)
            data = data.replace(b"asv3nd3r/skill-publisher", b"demo/demo")
            (self.repo / name).write_bytes(data + ("\n" + extra + "\n").encode("utf-8"))
        return args

    def test_bilingual_zip_autolink_matches_markdown_and_selects_asset(self):
        url = "https://github.com/demo/demo/releases/latest/download/custom.zip"
        args = self.bilingual_profile(f"<{url}>", f"[ZIP]({url})")
        result = self.invoke(*args, "--require-bilingual")
        self.assertEqual(result["readme_pair"]["status"], "PASS")
        self.assertEqual(result["asset"], "custom.zip")
        self.assertFalse((self.out / "demo.zip").exists())
        report = self.invoke("audit", self.repo, "--strict", "--require-bilingual",
                             "--zip", self.out / "custom.zip", "--manifest", self.out / "MANIFEST.json")
        self.assertTrue(report["manifest_verified"])

    def test_hidden_download_does_not_choose_an_asset(self):
        url = "https://github.com/demo/demo/releases/latest/download/custom.zip"
        args = self.bilingual_profile(f"<!-- <{url}> -->", "")
        result = self.invoke(*args, "--require-bilingual")
        self.assertEqual(result["asset"], "demo.zip")
        self.assertTrue((self.out / "demo.zip").is_file())

    def test_bilingual_zip_autolinks_disagree_before_writing(self):
        url = "https://github.com/demo/demo/releases/latest/download/"
        args = self.bilingual_profile(f"<{url}custom.zip>", f"<{url}other.zip>")
        result = self.invoke(*args, "--require-bilingual", code=1)
        self.assertIn("ZIP", str(result["readme_pair"]["issues"]))
        self.assertFalse(self.out.exists())

    def test_bilingual_zip_autolink_conflicts_with_asset_override(self):
        link = "<https://github.com/demo/demo/releases/latest/download/custom.zip>"
        args = self.bilingual_profile(link, link)
        result = self.invoke(*args, "--require-bilingual", "--asset", "other.zip", code=1)
        self.assertEqual(result["readme_pair"]["status"], "PASS")
        self.assertTrue(result["repository_conflict"])
        self.assertFalse(self.out.exists())

    def test_bilingual_partial_pair_advice_and_markdown_report(self):
        self.bilingual_profile()
        (self.repo / "README.ru.md").unlink()
        args = ("audit", self.repo, "--strict")
        advisory = self.invoke(*args)
        self.assertEqual(advisory["blockers"], [])
        self.assertEqual(advisory["policy_issues"], [])
        self.assertIn("Supply a nonempty README.ru.md.", advisory["recommendations"])
        for flags, mode, code in (((), "advisory", 0), (("--require-bilingual",), "required", 1)):
            with self.subTest(mode=mode):
                report = self.invoke(*args, *flags, code=code, markdown=True)
                self.assertIn(f"## Bilingual README structure · INCOMPLETE ({mode})", report)
                self.assertIn("README.ru.md · 0 prompts · 0 conversations", report)
                self.assertIn("Supply a nonempty README.ru.md.", report)

    def test_bilingual_candidate_keeps_both_readmes_outside_install(self):
        args = self.bilingual_profile()
        candidate = self.invoke(*args, "--require-bilingual")
        self.assertEqual(candidate["readme_pair"]["status"], "PASS")
        self.assertEqual(set(candidate["files"]), {"SKILL.md", "LICENSE"})
        ru = self.repo / "README.ru.md"
        ru.write_bytes(ru.read_bytes().replace(b"](README.md)", b"](missing.md)"))
        report = self.invoke("audit", self.repo, "--require-bilingual", "--zip", self.out / "demo.zip", code=1)
        self.assertEqual(report["verified_zip"]["matched_files"], 2)
        self.assertIn("switch", str(report["blockers"]))

    def test_russian_readme_document_safety(self):
        ru = self.repo / "README.ru.md"
        key = b"ghp_" + b"x"*36
        for data in (key, b"\xff", b"x" * (2**20 + 1)):
            ru.write_bytes(data)
            report = self.invoke("audit", self.repo, code=1)
            self.assertIn("README.ru.md", str(report["package_errors"]))
            self.assertNotIn(key.decode(), str(report))

    def test_real_zip_outside_checkout(self):
        for name in ("README.md", "README.ru.md"):
            self.assertIn(b"https://github.com/asv3nd3r/skill-publisher/releases/latest/download/skill-publisher.zip",
                          (ROOT / name).read_bytes())
        report = self.invoke("prepare", ROOT, "--version", "0.8.1", "--out", self.out, "--require-bilingual")
        self.assertEqual(report["asset"], "skill-publisher.zip")
        self.assertEqual(report["latest_changelog"], "0.8.1")
        self.assertEqual(len(report["files"]), 18)
        archive = self.out / "skill-publisher.zip"
        self.assertEqual(self.invoke("audit", ROOT, "--zip", archive)["verified_zip"], report["verified_zip"])
        for parent in (".agents/skills", ".claude/skills"):
            project = self.home / "empty project" / parent
            with zipfile.ZipFile(archive) as z:
                z.extractall(project)
            installed = project / "skill-publisher/scripts/publish.py"
            self.assertEqual(self.invoke("audit", self.repo, cli=installed)["name"], "demo")
            self.license.rename(self.repo / "absent")
            self.invoke("audit", self.repo, cli=installed, code=1)
            (self.repo / "absent").rename(self.license)


if __name__ == "__main__":
    unittest.main()
