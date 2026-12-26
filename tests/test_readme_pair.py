"""Exercise the shipped templates and bounded structural checks offline."""
from pathlib import Path
import re
import runpy
import unittest

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / ".agents/skills/skill-publisher"
inspect_pair = runpy.run_path(str(SKILL / "scripts/readme_pair.py"))["inspect_pair"]
FIELDS = re.compile(r"\{\{SP_([A-Z0-9_]+)\}\}")


def template(suffix):
    return (SKILL / f"assets/readme-template{suffix}.md").read_text(encoding="utf-8")


def sample(suffix):
    values = {"OWNER": "org", "REPO": "demo", "ASSET": "demo", "NAME": "demo"}
    prefix = "Пример " if suffix else "Sample "
    return FIELDS.sub(lambda m: values.get(m[1], prefix + m[1]), template(suffix))


class ReadmePairTests(unittest.TestCase):
    def setUp(self):
        self.en, self.ru = sample(""), sample(".ru")

    def test_publisher_readmes(self):
        pair = inspect_pair(*[(ROOT / path).read_text(encoding="utf-8") for path in ("README.md", "README.ru.md")])
        self.assertEqual(pair["issues"], [])
        self.assertEqual(pair["status"], "PASS")

    def test_template_round_trip(self):
        self.assertCountEqual(FIELDS.findall(template("")), FIELDS.findall(template(".ru")))
        self.assertTrue(inspect_pair(template(""), template(".ru"))["issues"])
        pair = inspect_pair(self.en, self.ru.replace("\n", "\r\n"))
        self.assertEqual(pair["issues"], [])
        for row in pair["files"].values():
            self.assertEqual((row["prompts"], row["conversations"]), (3, 2))

    def test_missing_or_broken_switch(self):
        for ru in ("", "    " + self.ru, "\t" + self.ru,
                   self.ru.replace("](README.md)", "](README.ru.md)"),
                   self.ru.replace("](README.md)", "](https://example.org/README.md)")):
            with self.subTest(length=len(ru)):
                report = inspect_pair(self.en, ru)
                self.assertFalse(report["files"]["README.ru.md"]["switch"])
                self.assertTrue(report["issues"])
        self.assertTrue(inspect_pair(self.en.replace("README.ru.md", "README.RU.md"), self.ru)["issues"])

    def test_placeholders_and_different_install_targets(self):
        for ru in (self.ru + "\n{{SP_FIRST_REQUEST}}", self.ru.replace("add org/", "add other/"),
                   self.ru.replace("/demo.zip", "/changed.zip")):
            pair = inspect_pair(self.en, ru)
            self.assertTrue(pair["issues"])
            self.assertNotIn("other/", str(pair))

    def test_first_request_needs_output_after_the_fence(self):
        for ru in (self.ru.replace("Пример FIRST_REQUEST", ""),
                   self.ru.replace("Пример EXPECTED_RESULT", "<!-- hidden output -->")):
            self.assertFalse(inspect_pair(self.en, ru)["files"]["README.ru.md"]["expected_result"])

    def test_duplicate_prompts_and_extra_untranslated_prompt(self):
        repeated = self.en.replace("Sample CHECK_PROMPT", "sample common_prompt")
        self.assertEqual(inspect_pair(repeated, self.ru)["files"]["README.md"]["prompts"], 2)
        extra = self.en.replace("Sample CHECK_PROMPT |", "Sample CHECK_PROMPT |\n| More | Try an extra task |")
        self.assertTrue(inspect_pair(extra, self.ru)["issues"])

    def test_missing_turn_wrong_role_and_repeated_dialogue(self):
        marker = "> **Агент** · Пример FEASIBLE_RESULT"
        for ru in (self.ru.replace(marker, ""), self.ru.replace(marker, marker.replace("Агент", "Вы")),
                   self.ru.replace("TRY_TASK", "START_TASK").replace("ADAPT_TO_LIMIT", "FOLLOW_UP_ON_RESULT")):
            pair = inspect_pair(self.en, ru)
            self.assertEqual(pair["files"]["README.ru.md"]["conversations"], 1)
            self.assertTrue(pair["issues"])

    def test_hidden_or_fenced_content_cannot_supply_examples(self):
        for start, end in [("<!--", "-->"), ("~~~md", "~~~")]:
            # An inner template note would end the outer HTML comment.
            before, _, after = re.sub("<!--.*?-->", "", self.en, flags=re.S).partition("## What to ask")
            en = f"{before}{start}\n## What to ask{after}\n{end}\n"
            row = inspect_pair(en, self.ru)["files"]["README.md"]
            self.assertEqual((row["prompts"], row["conversations"]), (0, 0))
