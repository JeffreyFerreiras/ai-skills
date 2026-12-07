from __future__ import annotations

import importlib.util
import tempfile
import unittest
from pathlib import Path


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("build_docs", REPOSITORY_ROOT / "scripts/build-docs.py")
assert SPEC and SPEC.loader
build_docs = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(build_docs)


class DocumentationTests(unittest.TestCase):
    def create_skill(self, root: Path, name: str, summary: str = "Test a capability") -> None:
        skill = root / "skills" / name
        (skill / "agents").mkdir(parents=True)
        (skill / "SKILL.md").write_text(
            f"---\nname: {name}\ndescription: Test when asked.\n---\n# Example\n",
            encoding="utf-8",
        )
        (skill / "agents/openai.yaml").write_text(
            f"interface:\n  short_description: {summary!r}\n", encoding="utf-8"
        )

    def test_catalog_discovers_new_skills_and_metadata_changes(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.create_skill(root, "zulu")
            original = build_docs.catalog(root)
            self.create_skill(root, "alpha", "Check pipes | and brackets [carefully]")
            updated = build_docs.catalog(root)
            self.assertNotEqual(original, updated)
            self.assertLess(updated.index("[alpha]"), updated.index("[zulu]"))
            self.assertIn("skills/alpha/SKILL.md", updated)
            self.assertIn(r"\|", updated)
            (root / "skills/zulu/agents/openai.yaml").write_text(
                "interface:\n  short_description: Updated purpose\n", encoding="utf-8"
            )
            self.assertIn("Updated purpose", build_docs.catalog(root))
            self.assertNotEqual(updated, build_docs.catalog(root))

    def test_incomplete_skill_cannot_silently_disappear(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "skills/incomplete").mkdir(parents=True)
            with self.assertRaises(ValueError):
                build_docs.catalog(root)

    def test_generation_preserves_handwritten_content(self) -> None:
        source = f"Intro\n{build_docs.START}\nold\n{build_docs.END}\nFooter\n"
        expected = f"Intro\n{build_docs.START}\nnew\n{build_docs.END}\nFooter\n"
        self.assertEqual(expected, build_docs.replace_catalog(source, "new"))
        with self.assertRaises(ValueError):
            build_docs.replace_catalog("Missing delimiters", "new")

    def test_links_check_images_fragments_and_ignore_code_examples(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            document = root / "README.md"
            (root / "guide.md").write_text("# Working example\n", encoding="utf-8")
            document.write_text(
                '[guide](guide.md#working-example)\n[bad](guide.md#missing)\n'
                '<picture><source srcset="missing.png"><img src="also-missing.png" alt="Cycle"></picture>\n'
                '```markdown\n[example](not-a-file.md)\n```\n', encoding="utf-8"
            )
            errors = build_docs.check_links(root, [document])
            self.assertEqual(3, len(errors))
            self.assertTrue(any("#missing" in error for error in errors))
            self.assertFalse(any("not-a-file" in error for error in errors))

    def test_repository_catalog_is_current(self) -> None:
        readme = (REPOSITORY_ROOT / "README.md").read_text(encoding="utf-8")
        self.assertEqual(readme, build_docs.replace_catalog(readme, build_docs.catalog(REPOSITORY_ROOT)))

    def test_fenced_examples_do_not_create_links_or_anchors(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            document = root / "README.md"
            document.write_text(
                "   ~~~ html\n<a id='fake'></a>\n# Fake heading\n"
                "```\n[example](missing-example.md)\n  ~~~~\n"
                "<a name='explicit'></a>\n[valid](#explicit)\n"
                "[bad](#fake)\n[bad](#fake-heading)\n[real broken link](missing.md)\n"
                "```html\n<a id='unclosed'></a>\n[another example](also-missing.md)\n",
                encoding="utf-8",
            )
            self.assertEqual(["README.md: missing anchor #fake", "README.md: missing anchor #fake-heading",
                              "README.md: missing missing.md"], build_docs.check_links(root, [document]))
            self.assertEqual({"explicit"}, build_docs.anchors(document.read_text(encoding="utf-8")))

    def test_markdown_literal_contexts_preserve_visible_links_and_anchors(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            document = root / "README.md"
            document.write_text(
                "Use `<script>` and `<a id='literal'>` as code.\n\n"
                "<!--\n```md\n-->\n\n<a id='visible'></a>\n\n"
                "- An example\n\n  ```md\n  [example](hidden.md)\n\n"
                "[broken](missing.md) [visible](#visible) [bad](#literal)\n\n"
                "> ```md\n> [another example](hidden.md)\n> ```\n\n"
                "One\u2028two\u2028three [real](also-missing.md)\n\n"
                "```md\n[another example](hidden.md)\n```\n\n"
                "# ![Status](badge.svg) Setup\n\n[heading](#status-setup)\n\n"
                "<a id='a&amp;b'></a>\n\n[jump](#a&amp;b)\n\n"
                "<div>\n```text\n[literal text](hidden.md)\n```\n"
                "<img src='badge.svg'>\n</div>\n",
                encoding="utf-8",
            )
            (root / "badge.svg").touch()
            self.assertEqual(["README.md: missing missing.md", "README.md: missing anchor #literal",
                              "README.md: missing also-missing.md"],
                             build_docs.check_links(root, [document]))

    def test_repository_documentation_links_resolve(self) -> None:
        self.assertEqual([], build_docs.check_links(REPOSITORY_ROOT, build_docs.documents(REPOSITORY_ROOT)))

    def test_commonmark_destinations_and_literal_link_examples(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            doc = root / "README.md"
            (root / "API(v2).md").write_text("# Current\n", encoding="utf-8")
            (root / "diagram (v2).png").touch()
            doc.write_text(
                "[API](API(v2).md#current) ![diagram](<diagram (v2).png>)\n"
                "[broken](<missing guide.md>)\n"
                "Write `[example](example.md)` in a guide.\n\n"
                "[api][ref]\n\n[ref]: API(v2).md\n[unused]: <unused guide.md>\n"
                "[ref]: shadowed.md\n",
                encoding="utf-8",
            )
            self.assertEqual(["README.md: missing missing%20guide.md", "README.md: missing unused%20guide.md",
                              "README.md: missing shadowed.md"], build_docs.check_links(root, [doc]))


if __name__ == "__main__":
    unittest.main()
