"""Parity and regression tests for tools/check_links.py."""
from __future__ import annotations

import io
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
import tempfile
import unittest

from tools import check_links

REPO_ROOT = Path(__file__).resolve().parents[1]

# Byte-for-byte pattern shared with honua-server's documentation link gate.
# General punctuation (U+2000-U+206F) and supplemental punctuation (U+2E00-U+2E7F).
CANONICAL_SLUG_STRIP_PATTERN = (
    "[ -⁯⸀-⹿\\\\'!\"#$%&()*+,./:;<=>?@\\[\\]^`{|}~]"
)


def _write(root: Path, relative: str, text: str) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


class CheckLinksParityTests(unittest.TestCase):
    def test_slug_strip_pattern_matches_canonical_policy(self) -> None:
        self.assertEqual(check_links.SLUG_STRIP_RE.pattern, CANONICAL_SLUG_STRIP_PATTERN)

    def test_slug_rules(self) -> None:
        cases = {
            "Redis is optional; PostGIS is not": "redis-is-optional-postgis-is-not",
            "Authentication: 401 and 403": "authentication-401-and-403",
            "Availability SLO / error budget": "availability-slo--error-budget",
            "Promote L2 -> L1 criteria": "promote-l2---l1-criteria",
            "<code>Escaped</code> HTML": "escaped-html",
            "Under_scores and 'quotes'": "under_scores-and-quotes",
        }
        for heading, expected in cases.items():
            self.assertEqual(check_links.slugify(heading), expected)

    def test_duplicate_headings_get_numeric_suffixes(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            page = Path(directory) / "page.md"
            page.write_text("# Tools\n\n## Tools\n\n### Tools\n", encoding="utf-8")
            self.assertEqual(check_links.heading_anchors(str(page)), {"tools", "tools-1", "tools-2"})

    def test_headings_inside_fences_are_ignored(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            page = Path(directory) / "page.md"
            page.write_text(
                "# Real\n\n```bash\n# Not a heading\n```\n\n~~~\n## Also not\n~~~\n\n## Second\n",
                encoding="utf-8",
            )
            self.assertEqual(check_links.heading_anchors(str(page)), {"real", "second"})

    def test_links_inside_fences_are_ignored(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _write(
                root,
                "index.md",
                "```md\n[example](missing.md#not-real)\n```\n\n"
                "~~~markdown\n[other](also-missing.md)\n~~~\n",
            )
            checked, broken = check_links.check_links([str(root)], repo_root=root)
            self.assertEqual((checked, broken), (0, []))

    def test_fragment_matching_is_case_sensitive(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _write(root, "guide.md", "# Guide\n\n## What to watch\n")
            _write(root, "index.md", "See [watch](guide.md#What-To-Watch).\n")
            _, broken = check_links.check_links([str(root)], repo_root=root)
            self.assertEqual(len(broken), 1)
            self.assertIn("anchor '#What-To-Watch'", broken[0])

    def test_missing_file_and_anchor_fail(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _write(root, "guide.md", "# Guide\n\n## Real\n")
            _write(root, "index.md", "[a](missing.md) [b](guide.md#nope)\n")
            _, broken = check_links.check_links([str(root)], repo_root=root)
            self.assertEqual(len(broken), 2)
            self.assertTrue(any("file not found" in item for item in broken))
            self.assertTrue(any("anchor '#nope'" in item for item in broken))

    def test_external_and_scheme_links_are_skipped(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _write(
                root,
                "index.md",
                "[a](https://example.invalid/x#y) [b](mailto:x@y.invalid) "
                "[c](honua://dataset/x#y) [d](tel:+1) [e](data:text/plain,x)\n",
            )
            checked, broken = check_links.check_links([str(root)], repo_root=root)
            self.assertEqual((checked, broken), (0, []))

    def test_live_repository_passes(self) -> None:
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = check_links.main([])
        self.assertEqual(code, 0, msg=err.getvalue())
        self.assertIn("All internal relative links resolve", out.getvalue())

    def test_path_traversal_outside_repo_root_fails(self) -> None:
        with tempfile.TemporaryDirectory() as outer, tempfile.TemporaryDirectory() as repo_dir:
            outside = Path(outer) / "outside.md"
            outside.write_text("# Outside\n", encoding="utf-8")
            root = Path(repo_dir)
            rel = Path("..") / Path(outer).name / "outside.md"
            _write(root, "index.md", f"[escape]({rel.as_posix()})\n")
            _, broken = check_links.check_links([str(root)], repo_root=root)
            self.assertEqual(len(broken), 1)
            self.assertIn("escapes", broken[0].lower())

    def test_uppercase_external_schemes_are_skipped(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _write(root, "index.md", "[a](HTTPS://example.invalid/x) [b](Mailto:x@y.invalid)\n")
            checked, broken = check_links.check_links([str(root)], repo_root=root)
            self.assertEqual((checked, broken), (0, []))

    def test_nested_fence_length_and_closing_info_string(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _write(
                root,
                "index.md",
                "````md\n```md\n[fake](missing.md)\n```\n````\n",
            )
            checked, broken = check_links.check_links([str(root)], repo_root=root)
            self.assertEqual((checked, broken), (0, []))

    def test_inline_code_link_syntax_is_ignored(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _write(root, "index.md", "Write `[label](missing.md)` for docs.\n")
            checked, broken = check_links.check_links([str(root)], repo_root=root)
            self.assertEqual((checked, broken), (0, []))

    def test_broken_links_near_fences_and_backticks_are_reported(self) -> None:
        for text in ("- item\n\n  ```md\n  example\n    ```\n\n[broken](missing.md)\n",
                     "\\`[broken](missing.md)\\`\n", "``[broken](missing.md)`\n"):
            with self.subTest(text=text), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                _write(root, "index.md", text)
                _, broken = check_links.check_links([str(root)], repo_root=root)
                self.assertEqual(len(broken), 1)

    def test_a_link_example_in_a_nested_list_fence_is_ignored(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _write(root, "index.md", "- a\n  - b\n\n    ```md\n    [example](missing.md)\n    ```\n")
            self.assertEqual(check_links.check_links([str(root)], repo_root=root), (0, []))

    def test_a_null_byte_in_a_path_is_reported(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _write(root, "index.md", "[x](a%00.md)\n")
            _, broken = check_links.check_links([str(root)], repo_root=root)
            self.assertEqual(len(broken), 1)

    def test_a_root_outside_the_repository_keeps_its_own_links(self) -> None:
        with tempfile.TemporaryDirectory() as repository, tempfile.TemporaryDirectory() as other:
            root = Path(other)
            _write(root, "target.md", "# Target\n")
            _write(root, "index.md", "[ok](target.md)\n")
            self.assertEqual(check_links.check_links([other], repo_root=Path(repository)), (1, []))

    def test_url_encoded_path_and_uppercase_md_anchor(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _write(root, "my doc.MD", "# Heading\n\n## Real\n")
            _write(root, "index.md", "[ok](my%20doc.MD#real) [bad](my%20doc.MD#missing)\n")
            checked, broken = check_links.check_links([str(root)], repo_root=root)
            self.assertEqual(checked, 2)
            self.assertEqual(len(broken), 1)
            self.assertIn("anchor '#missing'", broken[0])


if __name__ == "__main__":
    unittest.main()
