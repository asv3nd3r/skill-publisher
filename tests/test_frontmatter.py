"""Portable frontmatter regression tests. Run with unittest discovery."""

from pathlib import Path
import runpy
import unittest


module = Path(__file__).with_name("frontmatter.py")
if not module.is_file():
    module = module.resolve().parents[1] / ".agents/skills/skill-publisher/scripts/frontmatter.py"
api = runpy.run_path(str(module))
parse = api["parse_frontmatter"]
DEFAULT = "name: demo\ndescription: Inspect a local file."


class FrontmatterTests(unittest.TestCase):
    def read(self, header=DEFAULT, body="Read it.", *, strict=False, crlf=False):
        errors, advice = [], []
        text = f"---\n{header}\n---\n{body}"
        fields, result = parse(text.replace("\n", "\r\n") if crlf else text, errors, advice, strict=strict)
        self.assertIsInstance(fields["name"], str)
        self.assertIsInstance(fields["description"], str)
        self.assertIsInstance(fields.get("license", ""), str)
        self.assertEqual(result, body.strip())
        return fields, errors, advice

    def test_simple_and_legacy_api(self):
        fields, errors, advice = self.read(crlf=True)
        self.assertFalse(errors + advice)
        self.assertEqual(fields, dict(name="demo", description="Inspect a local file."))
        self.assertEqual(api["frontmatter"](f"---\n{DEFAULT}\n---\nRead.", [], []),
                         ("demo", "Inspect a local file.", "Read."))

    def test_folded_literal_and_plain_continuations(self):
        for source, expected in (
            (">-\n  Read the input.\n  Report the headline.", "Read the input. Report the headline."),
            ("> # folded\n  A\n\n  B\n    code\n  D", "A\nB\n  code\nD\n"),
            ("|-\n  Key: value # literal\n  ---", "Key: value # literal\n---"),
            ("|+2\n  A\n  B\n", "A\nB\n\n"),
            ("|2-\n  A\n    B", "A\n  B"),
            ("A\n  second line.", "A second line."),
            ("A\n\n  second paragraph.", "A\nsecond paragraph."),
            ('"Read:\n  this line."', "Read: this line."),
            ("'Read\n  a file.'", "Read a file."),
            ("\n  Inline.", "Inline."),
        ):
            with self.subTest(source=source):
                fields, errors, _ = self.read("name: demo\ndescription: " + source + "\nlicense: MIT", crlf=True)
                self.assertFalse(errors)
                self.assertEqual(fields["description"], expected)
                self.assertEqual(fields["license"], "MIT")

    def test_strings_comments_and_block_metadata(self):
        text = ("# preamble\n'name': demo\n"
                "description: 'It''s a test: #1' # intent\n"
                'license: "License #1" # notice\n'
                "metadata:\n  author: Team # owner\n  version: '1.0'\n"
                "  'x:y': https://example.test/a#b\n  notes: >-\n    A\n    B")
        fields, errors, advice = self.read(text)
        self.assertFalse(errors + advice)
        self.assertEqual(fields["license"], "License #1")
        self.assertEqual(fields["description"], "It's a test: #1")
        self.assertEqual(fields["metadata"], {"author": "Team", "version": "1.0",
                                              "x:y": "https://example.test/a#b", "notes": "A B"})

    def test_inline_metadata(self):
        fields, errors, _ = self.read(DEFAULT + '\nmetadata: {"version":"1.0", name: "One, two", a: b} # note')
        self.assertFalse(errors)
        self.assertEqual(fields["metadata"], {"version": "1.0", "name": "One, two", "a": "b"})

    def test_control_characters_checked_before_stripping_comments(self):
        for header, position in (
            (DEFAULT + " # private\x00sample", 3),
            ("# private\x00sample\n" + DEFAULT, 2),
            (DEFAULT + "\nmetadata:\n  author: Guest # private\x01sample", 5),
            (DEFAULT + "\ncontext: fork # private\x00sample", 4),
        ):
            with self.subTest(header=header):
                _, errors, advice = self.read(header, crlf=True)
                self.assertIn(f"line {position}", errors[0])
                self.assertIn("malformed YAML", errors[0])
                if "\x00" in header:
                    self.assertIn("U+0000", errors[0])
                self.assertNotIn("private", str(errors + advice))

    def test_leading_blank_lines_before_block_indentation(self):
        for style in ("|-", ">-"):
            with self.subTest(style=style):
                header = f"name: demo\ndescription: {style}\n"
                fields, errors, _ = self.read(header + "    \n \n  Read.")
                self.assertEqual(fields["description"], "")
                self.assertIn("leading blank lines", errors[0])
                fields, errors, _ = self.read(header + "  \n \n  Read.")
                self.assertFalse(errors)
                self.assertEqual(fields["description"], "\n\nRead.")
        fields, errors, _ = self.read("name: demo\ndescription: |2-\n    \n  Read.")
        self.assertFalse(errors)
        self.assertEqual(fields["description"], "  \nRead.")
        self.assertTrue(self.read(DEFAULT + "\nmetadata:\n  note: |\n      \n    Read.")[1])

    def test_tab_position_matters(self):
        for value in ("\n \tRead.", "Read\n \tthis.", '"Read\n \tthis."', ">-\n \tRead."):
            with self.subTest(value=value):
                fields, errors, _ = self.read("name: demo\ndescription: " + value)
                self.assertIn("tab indentation", errors[0])
                self.assertEqual(fields["description"], "")
        fields, errors, _ = self.read("\t# note\nname:\tdemo\ndescription:\tRead. \t# note\nmetadata:\n  author:\tTeam")
        self.assertFalse(errors)
        self.assertEqual(fields, {"name": "demo", "description": "Read.", "metadata": {"author": "Team"}})
        self.assertIn("unsupported", self.read('name: demo\ndescription: "Read\tit."')[1][0])

    def test_profile_limits_are_distinct_from_syntax_errors(self):
        for raw in ("!!str Read.", "&label Read.", r'"Read\x20it."', r'"Read\U00000020it."', '"Read\\\n  it."'):
            with self.subTest(raw=raw):
                _, errors, _ = self.read("name: demo\ndescription: " + raw)
                self.assertIn("unsupported YAML", errors[0])
                self.assertNotIn("malformed", str(errors))
        for header in ("{name: demo, description: Read.}", "  name: demo\n  description: Read."):
            self.assertIn("unsupported YAML layout", self.read(header)[1][0])
        for raw in ('"Read', "'Read", r'"\xGG"', "|-\n   Read.\n  Again."):
            with self.subTest(raw=raw):
                _, errors, _ = self.read("name: demo\ndescription: " + raw)
                self.assertIn("malformed", errors[0])

    def test_invalid_metadata(self):
        for value in ("", "text", "[]", "\n  - foo", "\n  a: true", "\n  a: 2.4",
                      "\n  a: [unfinished", "\n  a:\n    b: nested", "\n  a: b\n    x: y",
                      "\n  a: one\n  'a': two", '\n  "": one', "\n  a: val\n b: two",
                      "\n  a: one\n  bad", "\n  123: v", "{a: 5}", "{a: b, a: x}", "{a: b",
                      "{a: [x]}", '{a: "x"y}', "\n\tbad: value", "{a: b} trailing"):
            with self.subTest(value=value):
                fields, errors, _ = self.read(DEFAULT + "\nmetadata: " + value)
                self.assertTrue(errors)
                self.assertNotIn("metadata", fields)

    def test_required_fields_and_invalid_names(self):
        for header in ("", "name: demo", "description: Read.", "name: demo\ndescription: ''",
                       DEFAULT + "\n'name': copy", DEFAULT + "\n  nested: value"):
            with self.subTest(header=header):
                self.assertTrue(self.read(header)[1])
        for name in ("", "Bad", "bad--name", "bad-", "-bad", "bad.name", "a" * 65, "a/b", "null"):
            with self.subTest(name=name):
                fields, errors, _ = self.read(f"name: {name}\ndescription: Read.")
                self.assertTrue(errors)
                self.assertEqual(fields["name"], "")

    def test_lengths(self):
        for key, limit in (("name", 64), ("description", 1024), ("compatibility", 500)):
            for size in (limit, limit + 1):
                with self.subTest(key=key, size=size):
                    values = {"name": "demo", "description": "Demo", key: "x" * size}
                    fields, errors, _ = self.read("\n".join(f"{k}: {v}" for k, v in values.items()))
                    self.assertEqual(bool(errors), size > limit)
                    self.assertEqual(len(fields.get(key, "")), size if size == limit else 0)

    def test_malformed_or_wrong_scalar_types(self):
        for raw in ("", "   ", "null", "ON", "~", "false", "-0.5", "1e2", "0xff", "2026-01-01",
                    "!custom text", "&anchor text", "*alias", "topic: detail", "[]", "[bad", "{}",
                    "\n  - Read\n  - Bash", "\n  x: y", '"a" junk', "'unterminated", '"a"#comment',
                    '"\\ud800"', '"\\u0000"', ">-\n   text\n  bad",
                    ">\n  ok\n # stopped\n  bad", "ok\n  # stopped\n  bad"):
            for key in ("description", "compatibility", "license", "allowed-tools"):
                with self.subTest(raw=raw, key=key):
                    base = "name: demo" if key == "description" else DEFAULT
                    fields, errors, _ = self.read(base + f"\n{key}: {raw}")
                    self.assertTrue(errors)
                    self.assertFalse(fields.get(key))

    def test_client_extensions_and_permissions(self):
        header = DEFAULT + "\ncontext: fork\nallowed-tools: Bash(git:*) Bash(jq:*) Read"
        fields, errors, advice = self.read(header)
        self.assertFalse(errors)
        self.assertEqual(fields["allowed-tools"], "Bash(git:*) Bash(jq:*) Read")
        self.assertTrue(any("client-specific" in item for item in advice))
        self.assertTrue(self.read(header, strict=True)[1])
        self.assertTrue(self.read(header + "\ncontext: other")[1])

    def test_no_values_in_diagnostics(self):
        _, errors, advice = self.read(DEFAULT + "\nprivate-sample: value\nlicense: [private-sample")
        self.assertTrue(errors and advice)
        self.assertNotIn("private-sample", str(errors + advice))

    def test_body_and_delimiters(self):
        self.assertTrue(self.read(body="")[1])
        self.assertTrue(self.read(body="[TODO: finish]")[1])
        self.assertTrue(self.read(body="Line\n" * 501)[2])
        for text in (DEFAULT, "---\n" + DEFAULT, "---\n" + DEFAULT + "\n---more\n", "---\n---"):
            errors = []
            self.assertEqual(parse(text, errors, [])[0], {"name": "", "description": ""})
            self.assertTrue(errors)

    def test_instructional_name_examples_and_unfinished_scaffolds(self):
        for body in (
            "Store logs in `<skill-name>-workspace/` and open `reports/<skill-name>.html`.",
            "Replace the example path.\n```sh\nshow /tmp/<skill-name>.html\n```",
        ):
            with self.subTest(body=body):
                _, errors, advice = self.read(body=body, strict=True)
                self.assertFalse(errors)
                self.assertTrue(any("code examples" in issue for issue in advice))
        for body in ("# <skill-name>\nRead a file.", "`<skill-name>`", "Use `<skill-name>`.\n# <SKILL-NAME>",
                     "Use `<skill-name>`.\n[TODO: finish]", "Edit `<skill-name> here."):
            with self.subTest(body=body):
                self.assertTrue(self.read(body=body)[1])
        self.assertTrue(self.read(DEFAULT + "\nmetadata:\n  title: '`<skill-name>`'")[1])


if __name__ == "__main__":
    unittest.main()
