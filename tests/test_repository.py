from __future__ import annotations

import re
import unittest
from pathlib import Path

import yaml


REPOSITORY = Path(__file__).resolve().parents[1]
SKILLS = REPOSITORY / "skills"
TEXT_SUFFIXES = {".md", ".py", ".json", ".yaml", ".yml", ".base", ".txt"}


class RepositoryTests(unittest.TestCase):
    def test_skill_frontmatter_and_folder_names(self) -> None:
        for skill_dir in sorted(path for path in SKILLS.iterdir() if path.is_dir()):
            skill_path = skill_dir / "SKILL.md"
            self.assertTrue(skill_path.exists(), f"缺少 {skill_path}")
            text = skill_path.read_text(encoding="utf-8")
            match = re.match(r"^---\n(.*?)\n---\n", text, re.DOTALL)
            self.assertIsNotNone(match, f"{skill_path} 缺少合法 frontmatter")
            metadata = yaml.safe_load(match.group(1))
            self.assertEqual({"name", "description"}, set(metadata))
            self.assertEqual(skill_dir.name, metadata["name"])
            self.assertRegex(metadata["name"], r"^[a-z0-9-]{1,63}$")

    def test_repository_contains_no_private_markers(self) -> None:
        forbidden = {
            "private vault path": re.compile(r"D:[/\\]我的本地笔记", re.IGNORECASE),
            "private user path": re.compile(r"C:[/\\]Users[/\\]wu", re.IGNORECASE),
            "fixed python path": re.compile(r"C:[/\\]Python\d+", re.IGNORECASE),
            "personal salutation": re.compile("老吴"),
            "private family name": re.compile("可可|菲菲"),
            "credential assignment": re.compile(r"(?i)(api[_-]?key|token|password|secret)\s*[:=]\s*['\"][^'\"]+"),
        }
        findings: list[str] = []
        for path in REPOSITORY.rglob("*"):
            if not path.is_file() or path.suffix.lower() not in TEXT_SUFFIXES:
                continue
            relative = path.relative_to(REPOSITORY)
            if any(part in {".git", ".venv", "__pycache__"} for part in relative.parts):
                continue
            if relative == Path("tests/test_repository.py"):
                continue
            text = path.read_text(encoding="utf-8")
            for label, pattern in forbidden.items():
                if pattern.search(text):
                    findings.append(f"{relative}: {label}")
        self.assertEqual([], findings)

    def test_no_generated_python_cache_is_tracked(self) -> None:
        caches = [
            path
            for root in (SKILLS, REPOSITORY / "examples", REPOSITORY / "tools")
            for path in root.rglob("__pycache__")
        ]
        self.assertEqual([], caches)

    def test_mastery_skill_has_no_committed_local_settings(self) -> None:
        self.assertFalse((SKILLS / "obsidian-cognition-mastery" / "settings.local.json").exists())


if __name__ == "__main__":
    unittest.main()
