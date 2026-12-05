"""Compatibility and workflow regressions, using only a temporary project."""

import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


CLI = Path(__file__).resolve().parents[1] / "scripts" / "openlog.py"


class CatalogWorkflow(unittest.TestCase):
    def setUp(self):
        project = TemporaryDirectory()
        self.addCleanup(project.cleanup)
        self.root = Path(project.name)
        self.directory = self.root / "OpenLog"
        self.index = self.directory / "INDEX.md"

    def cli(self, *args, ok=True):
        run = subprocess.run([sys.executable, str(CLI), "--root", str(self.root), *args],
                             text=True, capture_output=True)
        self.assertEqual(run.returncode == 0, ok, (args, run.stdout, run.stderr))
        return run.stdout

    def find(self, query, ok=True):
        return json.loads(self.cli("find", query, ok=ok))

    def add(self, ident, *options, kind="module"):
        self.cli("add", kind, ident, "--purpose", "Test module", *options)

    def test_resolution_move_and_status(self):
        self.cli("init", "--lang", "zh")
        self.add("game", "--name", "玩法", kind="category")
        self.add("Combat", "--parent", "game", "--name", "战斗")
        self.add("Damage", "--parent", "Combat", "--name", "结算", "--alias", "算伤")
        self.add("Economy", "--name", "经济", kind="category")
        self.add("Ledger", "--name", "结算", "--parent", "Economy", "--alias", "damage")
        self.assertFalse((self.directory / "game").exists())
        dossier = self.directory / "Damage"
        self.assertEqual({p.name for p in dossier.iterdir()}, {"CURRENT.md", "ARCHITECTURE.md", "DEV_LOG.md"})
        (dossier / "DEV_LOG.md").write_text("history")
        for query in ("damage", "战斗/结算", "/玩法/战斗/结算", "算伤"):
            self.assertEqual(self.find(query)["directory"], "OpenLog/Damage")
        self.assertEqual(self.find("/战斗/结算", ok=False)["result"], "missing")
        self.assertEqual([n["path"] for n in self.find("结算", ok=False)["candidates"]],
                         ["/玩法/战斗/结算", "/经济/结算"])
        self.assertEqual(self.find("est modu", ok=False)["result"], "ambiguous")
        self.assertEqual([json.loads(line)["id"] for line in self.cli("browse", "玩法").splitlines()],
                         ["Combat"])
        self.assertEqual([json.loads(line)["id"] for line in self.cli("browse", "玩法", "--recursive").splitlines()],
                         ["Combat", "Damage"])
        self.cli("edit", "Combat", "--parent", "Economy", "--name", "战斗系统")
        self.assertEqual(self.find("Damage")["path"], "/经济/战斗系统/结算")
        self.assertEqual(self.find("/玩法/战斗/结算", ok=False)["result"], "missing")
        self.cli("edit", "Damage", "--status", "paused")
        self.assertEqual(self.find("Damage")["status"], "🟡 paused")
        self.assertEqual((dossier / "DEV_LOG.md").read_text(), "history")

    def test_legacy_round_trip(self):
        self.directory.mkdir()
        for headers in ["| 模块 | 一句话定位 | 状态 | 负责人 |", "| Module | One-line definition | Status | Owner |"]:
            with self.subTest(headers=headers):
                pre = "# Project rules\r\n\r\n"
                tail = "\r\n## Notes\r\nKeep this.\r\n"
                original = pre + headers + "\r\n| --- | --- | --- | --- |\r\n| `Combat` | A \\| B | 🟢 active | Jo |\r\n" + tail
                self.index.write_bytes(original.encode())
                self.assertEqual(self.find("Combat")["purpose"], "A | B")
                self.cli("browse")
                self.cli("check")
                self.cli("init")
                self.assertEqual(self.index.read_bytes(), original.encode())
                self.cli("edit", "Combat", "--status", "done")
                self.assertIn(headers, self.index.read_bytes().decode())
                self.add("CombatUI")
                self.assertEqual(json.loads(self.cli("check"))["format"], "flat")
                self.add("game", kind="category")
                self.cli("edit", "Combat", "--parent", "game")
                self.assertEqual(self.find("Combat")["path"], "/game/Combat")
                migrated = self.index.read_bytes().decode()
                self.assertTrue(migrated.startswith(pre))
                self.assertTrue(migrated.endswith(tail))
                self.assertIn("A \\| B", migrated)
                self.assertIn("| Jo |", migrated)
                self.assertEqual(self.find("Combat")["status"], "✅ done")

    def test_rejected_changes_leave_state_intact(self):
        self.cli("init")
        self.add("A", kind="category")
        self.add("B", "--name", "Child", "--parent", "A")
        before = self.index.read_bytes()
        for change in [("edit", "A", "--parent", "B"), ("edit", "B", "--parent", "missing"),
                       ("add", "module", "b", "--purpose", "duplicate"),
                       ("add", "module", "C", "--name", "child", "--parent", "A", "--purpose", "duplicate"),
                       ("add", "module", "../C", "--purpose", "invalid"),
                       ("edit", "A", "--status", "done")]:
            self.cli(*change, ok=False)
            self.assertEqual(self.index.read_bytes(), before)
        self.assertFalse((self.directory / "C").exists())
        (self.directory / "Occupied").mkdir()
        (self.directory / "Occupied" / "DEV_LOG.md").write_text("keep me")
        self.cli("add", "module", "Occupied", "--purpose", "collision", ok=False)
        self.assertEqual(self.index.read_bytes(), before)
        self.assertEqual((self.directory / "Occupied" / "DEV_LOG.md").read_text(), "keep me")
        (self.directory / ".openlog-write-lock").mkdir()
        self.cli("edit", "B", "--parent", "", ok=False)
        self.assertEqual(self.index.read_bytes(), before)
        self.assertEqual(self.find("B")["path"], "/A/Child")

    def test_only_actual_catalog_is_modified(self):
        self.directory.mkdir()
        sample = "| Module | One-line definition | Status |\n|---|---|---|\n"
        example = "```md\n" + sample + "```\n\n"
        self.index.write_text(example + sample + "| A | Old | active |")
        self.add("B", "--alias", "second")
        self.assertEqual(self.find("second")["id"], "B")
        self.assertTrue(self.index.read_text().startswith(example))
        valid = self.index.read_text()
        for invalid in [valid + "\n" + sample, valid + "| broken | row |\n"]:
            self.index.write_text(invalid)
            self.cli("edit", "B", "--name", "Changed", ok=False)
            self.assertEqual(self.index.read_text(), invalid)


if __name__ == "__main__":
    unittest.main()
