"""Regression tests for Obsidian vault paths and filesystem validation."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
TARGET = "Operating%20Systems/Compilers,%20Linkers,%20and%20Program%20Loading.md"
HEADING = "#Compilation%20and%20Assembly"


class LinkTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.vault = Path(self.temp.name)
        self.source = self.vault / "Technologies" / "Python" / "Python Internals.md"
        self.source.parent.mkdir(parents=True)
        destination = self.vault / "Operating Systems" / "Compilers, Linkers, and Program Loading.md"
        destination.parent.mkdir(parents=True)
        destination.write_text(
            "# Compilers\n\n## Compilation and Assembly\n\n## Code, Callables, and Activations\n\n## Stage (Optional)\n\n## `SO_REUSEPORT`\n",
            encoding="utf-8",
        )

    def run_script(self, script: str, *args: str, expected: int = 0) -> str:
        result = subprocess.run(
            [sys.executable, str(SCRIPTS / script), *args],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, expected, result.stdout + result.stderr)
        return result.stdout + result.stderr

    def test_old_relative_link_is_detected_and_normalized(self) -> None:
        self.source.write_text(
            "[Compilation](../../Operating%20Systems/Compilers%2C%20Linkers%2C%20and%20Program%20Loading.md"
            + HEADING + ")\n",
            encoding="utf-8",
        )
        output = self.run_script("validate_markdown_links.py", str(self.source), "--vault-root", str(self.vault), expected=1)
        self.assertIn("missing_files=0", output)
        self.assertIn("noncanonical_paths=1", output)

        self.run_script("normalize_markdown_links.py", str(self.source), "--vault-root", str(self.vault))
        self.assertIn(f"({TARGET}{HEADING})", self.source.read_text(encoding="utf-8"))
        output = self.run_script("validate_markdown_links.py", str(self.source), "--vault-root", str(self.vault))
        self.assertIn("noncanonical_paths=0", output)
        self.assertIn("missing_anchors=0", output)

    def test_percent_encoded_commas_do_not_bind_to_ghost_file(self) -> None:
        ghost = self.vault / "Operating Systems" / "Compilers%2C Linkers%2C and Program Loading.md"
        ghost.touch()
        self.source.write_text(
            "[Compilation](Operating%20Systems/Compilers%2C%20Linkers%2C%20and%20Program%20Loading.md"
            + HEADING + ")\n",
            encoding="utf-8",
        )
        output = self.run_script("validate_markdown_links.py", str(self.source), "--vault-root", str(self.vault), expected=1)
        self.assertIn("noncanonical_paths=1", output)
        self.run_script("normalize_markdown_links.py", str(self.source), "--vault-root", str(self.vault))
        self.assertIn(f"({TARGET}{HEADING})", self.source.read_text(encoding="utf-8"))

    def test_vault_path_and_wikilink_conversion(self) -> None:
        self.source.write_text(f"[Compilation]({TARGET}{HEADING})\n", encoding="utf-8")
        output = self.run_script("validate_markdown_links.py", str(self.source), "--vault-root", str(self.vault))
        self.assertIn("missing_files=0", output)
        self.assertIn("noncanonical_paths=0", output)

        self.source.write_text("[[Operating Systems/Compilers, Linkers, and Program Loading#Compilation and Assembly]]\n", encoding="utf-8")
        self.run_script("normalize_markdown_links.py", str(self.source), "--vault-root", str(self.vault))
        self.assertIn(f"({TARGET}{HEADING})", self.source.read_text(encoding="utf-8"))

    def test_encoded_comma_in_heading_is_normalized(self) -> None:
        self.source.write_text(f"[Code]({TARGET}#Code%2C%20Callables%2C%20and%20Activations)\n", encoding="utf-8")
        output = self.run_script("validate_markdown_links.py", str(self.source), "--vault-root", str(self.vault), expected=1)
        self.assertIn("noncanonical_anchors=1", output)
        self.run_script("normalize_markdown_links.py", str(self.source), "--vault-root", str(self.vault))
        self.assertIn("#Code,%20Callables,%20and%20Activations", self.source.read_text(encoding="utf-8"))
        output = self.run_script("validate_markdown_links.py", str(self.source), "--vault-root", str(self.vault))
        self.assertIn("noncanonical_anchors=0", output)

    def test_heading_and_missing_target_still_fail(self) -> None:
        self.source.write_text(f"[Bad]({TARGET}#No%20such%20heading)\n", encoding="utf-8")
        output = self.run_script("validate_markdown_links.py", str(self.source), "--vault-root", str(self.vault), expected=1)
        self.assertIn("missing_anchors=1", output)
        self.source.write_text("[Missing](Operating%20Systems/Missing.md)\n", encoding="utf-8")
        output = self.run_script("validate_markdown_links.py", str(self.source), "--vault-root", str(self.vault), expected=1)
        self.assertIn("missing_files=1", output)

    def test_single_file_requires_explicit_vault_root(self) -> None:
        self.source.write_text("# Python Internals\n", encoding="utf-8")
        for script in ("normalize_markdown_links.py", "validate_markdown_links.py"):
            output = self.run_script(script, str(self.source), expected=2)
            self.assertIn("pass --vault-root", output)

    def test_directory_run_skips_hidden_tool_files(self) -> None:
        self.source.write_text(f"[Compilation]({TARGET}{HEADING})\n", encoding="utf-8")
        hidden = self.vault / ".uv-cache" / "bad.md"
        hidden.parent.mkdir()
        hidden.write_bytes(b"\xb0")
        self.run_script("normalize_markdown_links.py", str(self.vault))
        output = self.run_script("validate_markdown_links.py", str(self.vault))
        self.assertIn("missing_files=0", output)

    def test_unique_basename_recovers_moved_note_but_ambiguity_does_not(self) -> None:
        self.source.write_text(f"[Compilation](Compilers,%20Linkers,%20and%20Program%20Loading.md{HEADING})\n", encoding="utf-8")
        self.run_script("normalize_markdown_links.py", str(self.source), "--vault-root", str(self.vault))
        self.assertIn(f"({TARGET}{HEADING})", self.source.read_text(encoding="utf-8"))

        duplicate = self.vault / "Another" / "Compilers, Linkers, and Program Loading.md"
        duplicate.parent.mkdir()
        duplicate.write_text("# Other\n", encoding="utf-8")
        self.source.write_text(f"[Compilation](Compilers,%20Linkers,%20and%20Program%20Loading.md{HEADING})\n", encoding="utf-8")
        output = self.run_script("validate_markdown_links.py", str(self.source), "--vault-root", str(self.vault), expected=1)
        self.assertIn("missing_files=1", output)

    def test_parenthesized_heading_is_parsed_as_one_destination(self) -> None:
        self.source.write_text("[Stage](../../Operating%20Systems/Compilers,%20Linkers,%20and%20Program%20Loading.md#Stage%20(Optional))\n", encoding="utf-8")
        self.run_script("normalize_markdown_links.py", str(self.source), "--vault-root", str(self.vault))
        self.assertIn(f"({TARGET}#Stage%20%28Optional%29)", self.source.read_text(encoding="utf-8"))
        output = self.run_script("validate_markdown_links.py", str(self.source), "--vault-root", str(self.vault))
        self.assertIn("missing_anchors=0", output)

    def test_heading_punctuation_variant_normalizes_to_exact_text(self) -> None:
        self.source.write_text(f"[Code]({TARGET}#Code%20Callables%20and%20Activations)\n", encoding="utf-8")
        self.run_script("normalize_markdown_links.py", str(self.source), "--vault-root", str(self.vault))
        self.assertIn("#Code,%20Callables,%20and%20Activations", self.source.read_text(encoding="utf-8"))

    def test_heading_identifier_underscore_is_preserved(self) -> None:
        self.source.write_text(f"[Option]({TARGET}#SOREUSEPORT)\n", encoding="utf-8")
        output = self.run_script("validate_markdown_links.py", str(self.source), "--vault-root", str(self.vault), expected=1)
        self.assertIn("missing_anchors=1", output)
        self.source.write_text(f"[Option]({TARGET}#SO_REUSEPORT)\n", encoding="utf-8")
        self.run_script("normalize_markdown_links.py", str(self.source), "--vault-root", str(self.vault))
        self.assertIn("#SO_REUSEPORT", self.source.read_text(encoding="utf-8"))
        output = self.run_script("validate_markdown_links.py", str(self.source), "--vault-root", str(self.vault))
        self.assertIn("missing_anchors=0", output)


if __name__ == "__main__":
    unittest.main()
