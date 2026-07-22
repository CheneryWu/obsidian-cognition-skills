from __future__ import annotations

import subprocess
import sys
import unittest
from pathlib import Path


REPOSITORY = Path(__file__).resolve().parents[1]
VAULT = REPOSITORY / "examples" / "demo-vault"
AUDIT = REPOSITORY / "tools" / "audit-vault.py"


class DemoVaultTests(unittest.TestCase):
    def test_demo_vault_passes_contract_audit(self) -> None:
        result = subprocess.run(
            [sys.executable, str(AUDIT), "--vault", str(VAULT)],
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertIn("Vault 审计通过。", result.stdout)


if __name__ == "__main__":
    unittest.main()
