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

    def test_quotes_allow_wrapping_and_another_paragraph_in_both_languages(self):
        en = self.en.replace("Sample START_TASK", "Sample\n> START_TASK")
        ru = self.ru.replace("Пример FEASIBLE_RESULT", "Пример\n> FEASIBLE_RESULT\n>\n> Ещё один абзац.")
        self.assertEqual(inspect_pair(en, ru)["issues"], [])

    def test_quote_continuations_do_not_supply_a_role(self):
        for prefix in ("", "**You** · ", "**Narrator** · "):
            en = self.en.replace("**Agent** · Sample REFINED_RESULT", prefix + "Another line")
            self.assertEqual(inspect_pair(en, self.ru)["files"]["README.md"]["conversations"], 1)

    def test_same_question_split_differently_is_not_a_follow_up(self):
        en = self.en.replace("Sample FOLLOW_UP_ON_RESULT", "Sample\n> START_TASK")
        self.assertEqual(inspect_pair(en, self.ru)["files"]["README.md"]["conversations"], 1)

    def test_html_comment_literals_in_prompts_and_code_spans(self):
        for literal in ("`<!--`", "``literal ` <!--``", "```<!--```", "```html\n<!--\n```", "~~~html\n<!--\n~~~"):
            en = self.en.replace("Sample SAMPLE_INPUT", literal)
            with self.subTest(literal=literal):
                self.assertEqual(inspect_pair(en, self.ru)["issues"], [])
        ru = self.ru.replace("Пример FIRST_REQUEST", "Найди <!-- в HTML.")
        self.assertEqual(inspect_pair(self.en, ru)["issues"], [])

    def test_comment_after_code_stays_hidden(self):
        for intro in ("`<!--`", "```html\n<!--\n```"):
            en = self.en.replace("Sample SAMPLE_INPUT", intro + "\n<!--\n```text\nHidden\n```\n-->")
            en = en.replace("Sample FIRST_REQUEST", "")
            self.assertFalse(inspect_pair(en, self.ru)["files"]["README.md"]["first_request"])
        en = self.en.replace("Sample SAMPLE_INPUT", "`unmatched <!--")
        self.assertFalse(inspect_pair(en, self.ru)["files"]["README.md"]["first_request"])

    def test_indented_prompt_and_indented_fence_literal(self):
        for value in ("    Check this", "\tCheck this", "    ```\n    Check this"):
            en = self.en.replace("Sample FIRST_REQUEST", value)
            self.assertEqual(inspect_pair(en, self.ru)["issues"], [])

    def test_empty_heading_and_markup_do_not_count_as_a_result(self):
        for value in ("### Notes", "###### Notes", "<details>\n</details>", "### Notes\n<!-- Output -->"):
            en = self.en.replace("Sample EXPECTED_RESULT", value)
            with self.subTest(value=value):
                self.assertFalse(inspect_pair(en, self.ru)["files"]["README.md"]["expected_result"])
        en = self.en.replace("Sample EXPECTED_RESULT", "### Notes\n\nSee **three rows**.")
        self.assertEqual(inspect_pair(en, self.ru)["issues"], [])

    def test_zip_links_match_by_target_and_keep_filename_case(self):
        url = "https://github.com/org/demo/releases/latest/download/demo.zip"
        en = self.en.replace(f"[Download the install ZIP]({url})", f"<{url}>")
        self.assertNotEqual(en, self.en)
        query = en.replace(f"<{url}>", f"<{url}?download=1>")
        self.assertEqual(inspect_pair(query, self.ru)["issues"], [])
        self.assertEqual(inspect_pair(en, self.ru)["issues"], [])
        self.assertTrue(inspect_pair(en.replace("demo.zip", "Demo.zip"), self.ru)["issues"])
