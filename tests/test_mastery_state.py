from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


REPOSITORY = Path(__file__).resolve().parents[1]
DEMO_VAULT = REPOSITORY / "examples" / "demo-vault"
SCRIPT = REPOSITORY / "skills" / "obsidian-cognition-mastery" / "scripts" / "mastery_state.py"
COGNITION = "证据先于结论"
FIRST_CONCEPT = "证据、判断和行动必须分层"
SECOND_CONCEPT = "更新认知取决于判断是否变化"


class MasteryStateTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory(prefix="ocm-test-")
        self.vault = Path(self.temporary.name) / "demo-vault"
        shutil.copytree(DEMO_VAULT, self.vault)

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def run_script(self, *args: str) -> dict:
        result = subprocess.run(
            [sys.executable, str(SCRIPT), "--vault", str(self.vault), *args],
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        return json.loads(result.stdout)

    def mastery_text(self) -> str:
        return (self.vault / "00-领域入口" / "认知掌握度.md").read_text(encoding="utf-8")

    def test_status_discovers_demo_vault_without_private_defaults(self) -> None:
        state = self.run_script("status")

        self.assertEqual(str(self.vault.resolve()), state["vault"])
        self.assertEqual(2, state["counts"]["未测"])
        self.assertEqual([], state["due"])
        self.assertEqual(2, len(state["untested"]))

    def test_records_score_and_completes_round(self) -> None:
        session = self.run_script(
            "start-session",
            "--target",
            f"{COGNITION}｜{FIRST_CONCEPT}",
            "--date",
            "2026-07-22",
        )
        self.assertEqual(1, session["round"])

        result = self.run_script(
            "record",
            "--cognition",
            COGNITION,
            "--concept",
            FIRST_CONCEPT,
            "--dimension",
            "recall",
            "--score",
            "2",
            "--date",
            "2026-07-22",
        )
        self.assertEqual("理解中", result["status"])
        self.assertEqual("2026-07-25", result["next_review"])

        completed = self.run_script(
            "complete-concept",
            "--cognition",
            COGNITION,
            "--concept",
            FIRST_CONCEPT,
            "--date",
            "2026-07-22",
        )
        self.assertEqual("1", completed["finished_rounds"])
        state = self.run_script("status")
        self.assertEqual("-", state["runtime"]["待继续概念"])

    def test_zero_score_creates_error_and_clear_archives_it(self) -> None:
        self.run_script(
            "record",
            "--cognition",
            COGNITION,
            "--concept",
            SECOND_CONCEPT,
            "--dimension",
            "distinction",
            "--score",
            "0",
            "--date",
            "2026-07-22",
            "--question",
            "每次新增来源都应该重写认知正文吗？",
            "--error-model",
            "把新增证据误认为判断已经变化。",
            "--correct-boundary",
            "只增加依据时补来源；判断或边界变化时才改正文。",
        )
        self.assertIn(f"### {COGNITION}｜{SECOND_CONCEPT}", self.mastery_text())

        result = self.run_script(
            "record",
            "--cognition",
            COGNITION,
            "--concept",
            SECOND_CONCEPT,
            "--dimension",
            "distinction",
            "--score",
            "2",
            "--date",
            "2026-07-23",
            "--clear-error",
        )
        self.assertEqual("理解中", result["status"])
        text = self.mastery_text()
        self.assertNotIn(f"### {COGNITION}｜{SECOND_CONCEPT}", text)
        self.assertIn(f"2026-07-23｜{COGNITION}｜{SECOND_CONCEPT}：通过延迟复习纠正。", text)


if __name__ == "__main__":
    unittest.main()
