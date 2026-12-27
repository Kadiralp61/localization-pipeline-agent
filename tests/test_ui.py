"""Yerel web panelinin güvenlik ve davranış testleri (oyuna dokunmaz, ağa çıkmaz)."""
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from lpa.ui import server  # noqa: E402


class UiTests(unittest.TestCase):
    def test_redact_hides_possible_keys(self):
        self.assertIn("[REDACTED]", server.redact("gsk_abcdefgh1234"))
        self.assertIn(
            "GROQ_API_KEY=[REDACTED]",
            server.redact("GROQ_API_KEY=gsk_abcdefgh1234"),
        )

    def test_approval_gate(self):
        server._require_approval({"approved": True, "confirm": "APPROVE"})
        with self.assertRaises(ValueError):
            server._require_approval({"approved": False, "confirm": "APPROVE"})
        with self.assertRaises(ValueError):
            server._require_approval({"approved": True, "confirm": "approve"})
        with self.assertRaises(ValueError):
            server._require_approval({"approved": True})

    def test_apply_command_requires_approval_before_building(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                server.build_commands("apply", {"dest_dir": tmp})

    def test_text_allowlist(self):
        self.assertEqual(server._safe_text_path("tr.jsonl").name, "tr.jsonl")
        with self.assertRaises(ValueError):
            server._safe_text_path("../../.env")
        with self.assertRaises(ValueError):
            server._safe_text_path("secret.txt")

    def test_rollback_target_stays_in_mods(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                server._rollback_target(tmp)
            mods = Path(tmp) / "~mods"
            mods.mkdir()
            target = mods / "ZZZ_LPA_TR_P.pak"
            backup = Path(str(target) + ".bak")
            target.write_bytes(b"old")
            backup.write_bytes(b"backup")
            lines = server.do_rollback(tmp)
            self.assertEqual(target.read_bytes(), b"backup")
            self.assertTrue(any("kopyaland" in line for line in lines))

    def test_build_verify_is_fixed_three_step_chain(self):
        with tempfile.NamedTemporaryFile(suffix=".pak", delete=True) as handle:
            commands = server.build_commands(
                "build_verify",
                {
                    "pak": handle.name,
                    "internal_path": "Game/Content/Localization/Game/en/Game.locres",
                },
            )
        self.assertEqual(len(commands), 3)
        self.assertIn("extract_expected.py", commands[0][1])
        self.assertIn("-m", commands[1])
        self.assertIn("verify", commands[2])

    def test_bad_internal_path_rejected(self):
        with tempfile.NamedTemporaryFile(suffix=".pak", delete=True) as handle:
            with self.assertRaises(ValueError):
                server.build_commands(
                    "build_verify",
                    {"pak": handle.name, "internal_path": "../secret.locres"},
                )

    def test_job_manager_runs_without_network(self):
        manager = server.JobManager()
        manager.start("test", [[sys.executable, "-c", "print('pilot-ok')"]])
        deadline = time.time() + 15
        while True:
            snapshot = manager.current()
            if snapshot["status"] in ("done", "failed"):
                break
            if time.time() > deadline:
                self.fail("job timeout")
            time.sleep(0.05)
        self.assertEqual(snapshot["status"], "done")
        self.assertIn("pilot-ok", "\n".join(snapshot["lines"]))

    def test_static_files_contain_no_secret(self):
        env_key = ""
        env_path = server.REPO_ROOT / ".env"
        if env_path.is_file():
            for line in env_path.read_text(encoding="utf-8").splitlines():
                if line.startswith("GROQ_API_KEY="):
                    env_key = line.split("=", 1)[1].strip().strip('"').strip("'")
        for name in ("index.html", "app.js", "style.css", "gelismis.html", "gelismis.js", "gelismis.css"):
            text = (server.STATIC_DIR / name).read_text(encoding="utf-8")
            self.assertNotIn("gsk_", text)
            if env_key:
                self.assertNotIn(env_key, text)


if __name__ == "__main__":
    unittest.main(verbosity=2)
