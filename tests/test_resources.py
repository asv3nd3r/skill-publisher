"""Installation dependency checks over in-memory packages."""
from pathlib import Path, PurePosixPath
import runpy
import unittest


MODULE = Path(__file__).resolve().parents[1] / ".agents/skills/skill-publisher/scripts/resources.py"
inspect_resources = runpy.run_path(str(MODULE))["inspect_resources"]


class ResourceTests(unittest.TestCase):
    def inspect(self, body, files=None, excluded=None, base="."):
        errors, advice = [], []
        payload = {"SKILL.md": body.encode(), **(files or {})}
        base = PurePosixPath(base)
        repo = {str(base / path): len(data) for path, data in payload.items()}
        repo.update(excluded or {})
        inspect_resources(payload, repo, base, errors, advice)
        return errors, advice

    def test_repository_file_omitted_from_install(self):
        for body in ("Read docs/notes.md.", "Read `docs/notes.md`.", "Read [notes](docs/notes.md#start).",
                     "Read [notes][n].\n\n[n]: docs/notes.md", "Read `README.md`."):
            with self.subTest(body=body):
                errors, _ = self.inspect(body, excluded={"docs/notes.md": 0, "README.md": 300})
                self.assertEqual(len(errors), 1)
                self.assertIn("docs/notes.md" if "notes" in body else "README.md", errors[0])
                self.assertIn("excluded", errors[0])

    def test_repository_paths_are_relative_to_selected_skill(self):
        body = "Read docs/notes.md."
        self.assertFalse(self.inspect(body, excluded={"docs/notes.md": 15}, base="skills/demo")[0])
        self.assertTrue(self.inspect(body, excluded={"skills/demo/docs/notes.md": 15}, base="skills/demo")[0])

    def test_command_resolution_from_reference(self):
        for command in ("python ../scripts/run.py", "python scripts/run.py", r"py -3 .\scripts\run.py",
                        'python "${CLAUDE_SKILL_DIR}/scripts/run.py"', "python $CLAUDE_SKILL_DIR/scripts/run.py"):
            with self.subTest(command=command):
                body = "[help](references/how.md)"
                files = {"references/how.md": f"```sh\n{command}\n```".encode()}
                errors, _ = self.inspect(body, files)
                self.assertEqual(len(errors), 1)
                self.assertIn("references/how.md", errors[0])
                self.assertIn("scripts/run.py", errors[0])
                files["scripts/run.py"] = b"raise SystemExit(1)"
                self.assertEqual(self.inspect(body, files), ([], []))

    def test_commands_and_quoted_paths(self):
        body = 'Run `scripts/run.sh sample.csv` and `python3 "./scripts/my script.py"`.'
        self.assertEqual(len(self.inspect(body)[0]), 2)
        files = {"scripts/run.sh": b"", "scripts/my script.py": b""}
        self.assertEqual(self.inspect(body, files), ([], []))

    def test_links_follow_source_directory_and_decode_paths(self):
        body = "[dir](./references/) [guide](references/how.md) [root](.) [section](#name)\n"
        body += "Look in `${CLAUDE_SKILL_DIR}/references/`."
        files = {"references/how.md": b'[doc](a%20b.md#s "intro") ![pic](<../assets/sub/../icon grey.png>)',
                 "references/a b.md": b"See [root](../) and [files](../assets).",
                 "assets/icon grey.png": b"data"}
        self.assertEqual(self.inspect(body, files), ([], []))
        del files["assets/icon grey.png"]
        self.assertEqual(len(self.inspect(body, files)[0]), 2)

    def test_icons_require_installed_files_relative_to_skill(self):
        files = {"agents/openai.yaml": b'interface:\n  icon_small: "./assets/small.png" # UI\n'
                                       b"  icon_large: assets/large.svg\n"}
        self.assertEqual(len(self.inspect("Help", files)[0]), 2)
        files.update({"assets/small.png": b"data", "assets/large.svg": b"data"})
        self.assertEqual(self.inspect("Help", files), ([], []))

    def test_illustrative_links_and_unrelated_inputs(self):
        body = ("Write `[label](example.md)` or `[guide](docs/notes.md)`.\n"
                "~~~markdown\n[link](references/demo.md)\n~~~\n"
                "[online](https://example.org/scripts/example.py) [guide](references/guide.md)")
        files = {"references/guide.md": b"Export `OUTPUT.mp4` with H.264 and FFmpeg 5.0+."}
        self.assertEqual(self.inspect(body, files, {"docs/notes.md": 40}), ([], []))
        self.assertTrue(self.inspect(body + "\n[link](example.md)", files)[0])

    def test_deduplicate_missing_paths_and_keep_uncertain_targets_advisory(self):
        body = "Use [guide](references/guide.md) and `references/guide.md`. See [x](assets/${theme}.png)."
        errors, advice = self.inspect(body)
        self.assertEqual(len(errors), 1)
        self.assertEqual(len(advice), 1)
        self.assertIn("theme", advice[0])

    def test_links_outside_package_do_not_resolve_from_checkout(self):
        errors, _ = self.inspect("[parent](../README.md)", excluded={"README.md": 42}, base="demo")
        self.assertEqual(len(errors), 1)


if __name__ == "__main__":
    unittest.main()
