"""Compatibility and workflow regressions, using only a temporary project."""

import json
import os
from pathlib import Path
import shutil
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

    def test_mode_is_project_local_and_independent_of_catalogue(self):
        self.assertEqual(json.loads(self.cli("mode")), {"mode": "manual"})
        self.assertFalse(self.directory.exists())
        self.cli("init", "--lang", "en")
        before = self.index.read_bytes()
        config = self.directory / "config.json"
        self.assertFalse(json.loads(self.cli("wrapup-check", "task-completed"))["wrap"])
        self.assertFalse(config.exists())
        config.write_text('{"team": "测试"}', encoding="utf-8")
        self.assertEqual(json.loads(self.cli("mode"))["mode"], "manual")
        self.cli("mode", "task")
        with TemporaryDirectory() as other:
            result = subprocess.check_output([sys.executable, str(CLI), "mode"], cwd=other)
            self.assertEqual(json.loads(result), {"mode": "manual"})
        self.cli("init")
        self.cli("mode", "other", ok=False)
        self.cli("add", "module", "CONFIG.json", "--purpose", "reserved", ok=False)
        self.assertEqual(self.index.read_bytes(), before)
        self.assertEqual(json.loads(config.read_text(encoding="utf-8")),
                         {"team": "测试", "wrapup_mode": "task"})
        (self.directory / ".openlog-write-lock").mkdir()
        self.cli("mode", "commit", ok=False)
        self.assertEqual(json.loads(self.cli("mode"))["mode"], "task")

    def test_bad_config_cannot_trigger_wrapup(self):
        self.cli("init")
        config = self.directory / "config.json"
        for content in ("{", "[]", '{"wrapup_mode": []}', '{"wrapup_mode": "auto"}'):
            with self.subTest(content=content):
                config.write_text(content)
                check = json.loads(self.cli("check", ok=False))
                self.assertFalse(check["valid"])
                self.assertEqual(check["errors"][0][0], "invalid")
                self.cli("mode", ok=False)
                self.assertFalse(json.loads(self.cli("wrapup-check", "task-completed", ok=False))["wrap"])
                if content in ("{", "[]"):
                    self.cli("mode", "task", ok=False)
                self.assertEqual(config.read_text(), content)
        self.cli("mode", "manual")
        self.cli("check")

    def test_wrapup_events_and_manual_override(self):
        self.cli("init")
        self.add("A")
        dossier = self.directory / "A"
        (dossier / "HANDOFF.md").write_text("pending")
        before = {p: p.read_bytes() for p in dossier.iterdir()}
        for mode in ("manual", "task", "milestone", "commit"):
            self.cli("mode", mode)
            for event in ("request", "task-completed", "milestone-accepted", "commit-completed"):
                with self.subTest(mode=mode, event=event):
                    if mode == "commit" and event == "commit-completed":
                        self.cli("wrapup-check", event, ok=False)  # no designated commit
                        continue
                    expected = event == "request" or (mode, event) in (
                        ("task", "task-completed"), ("milestone", "milestone-accepted"))
                    self.assertEqual(json.loads(self.cli("wrapup-check", event)),
                                     {"mode": mode, "wrap": expected})
            self.assertEqual(json.loads(self.cli("mode"))["mode"], mode)
        self.cli("wrapup-check", "milestone-started", ok=False)
        self.cli("wrapup-check", "request", "--commit", "abcd", ok=False)
        self.assertEqual({p: p.read_bytes() for p in dossier.iterdir()}, before)

    @unittest.skipUnless(shutil.which("git"), "requires Git")
    def test_designated_commit_is_verified_in_project(self):
        def git(*args):
            return subprocess.check_output(["git", "-C", str(self.root), *args], text=True).strip()

        self.cli("mode", "commit")
        git("init", "--quiet")
        check = ("wrapup-check", "commit-completed", "--commit")
        self.cli(*check, "deadbeef", ok=False)
        for message in ("designated", "unrelated"):
            git("-c", "user.name=Test", "-c", "user.email=test@example.org",
                "commit", "--quiet", "--allow-empty", "--no-gpg-sign", "-m", message)
        sha = git("rev-parse", "HEAD~1")
        for invalid in ("HEAD", "--help", "0" * 40, git("rev-parse", "HEAD^{tree}")):
            self.cli(*check, invalid, ok=False)
        for ref in (sha, sha[:10]):
            self.assertEqual(json.loads(self.cli(*check, ref)),
                             {"mode": "commit", "wrap": True, "commit": sha})

    def test_context_and_stale_guard(self):
        self.cli("init")
        self.cli("mode", "task")
        self.add("scope", kind="category")
        self.add("A", "--alias", "甲", "--parent", "scope")
        self.add("B")
        self.assertEqual(json.loads(self.cli("context", "scope"))["type"], "category")
        self.assertEqual(json.loads(self.cli("context", "test", ok=False))["result"], "ambiguous")
        self.assertEqual(json.loads(self.cli("context", "unknown", ok=False))["result"], "missing")
        folder = self.directory / "A"
        log = "".join(f"{i}\n" for i in range(40))
        (folder / "DEV_LOG.md").write_text(log + "outside-context")
        ctx = json.loads(self.cli("context", "甲"))
        self.assertEqual(ctx["module"], self.find("A"))
        self.assertEqual(ctx["mode"], "task")
        self.assertEqual(ctx["rules"], self.cli("rules").rstrip())
        self.assertEqual(ctx["dev_log"], log.rstrip())
        self.assertTrue(ctx["log_more"])
        self.assertNotIn("handoff", ctx)
        self.assertNotIn("git", ctx)
        self.assertEqual(ctx["current"], (folder / "CURRENT.md").read_text().rstrip())
        self.assertIn("Test module", ctx["architecture"])
        guard = ("wrapup-check", "task-completed", "--module", "A", "--base", ctx["base"])
        (self.directory / "B" / "CURRENT.md").write_text("unrelated")
        self.assertTrue(json.loads(self.cli(*guard))["wrap"])
        self.cli(*guard[:-2], ok=False)
        (folder / "CURRENT.md").write_text("new task")
        self.assertEqual(json.loads(self.cli(*guard, ok=False)),
                         {"wrap": False, "errors": [["stale", "A"]]})
        (folder / "CURRENT.md").write_text(ctx["current"])
        (folder / "HANDOFF.md").write_text("pending")
        self.cli(*guard, ok=False)
        self.assertEqual(json.loads(self.cli("context", "A"))["handoff"], "pending")
        self.assertEqual((folder / "CURRENT.md").read_text(), ctx["current"])

    def test_dossier_checks(self):
        self.cli("init", "--lang", "en")
        self.add("group", kind="category")
        self.add("A")
        folder = self.directory / "A"
        self.assertTrue(json.loads(self.cli("check"))["valid"])
        (folder / "CURRENT.md").rename(folder / "moved")
        for command in [("context", "A"), ("check",)]:
            result = json.loads(self.cli(*command, ok=False))
            self.assertEqual(result["errors"], [["missing", "A", "CURRENT.md"]])
        self.cli("check", "--index-only")
        (folder / "CURRENT.md").write_text("  ")
        self.assertEqual(json.loads(self.cli("check", ok=False))["errors"][0][0], "empty")
        (folder / "CURRENT.md").write_text("x\n" * 30)
        (folder / "DEV_LOG.md").write_text("x\n" * 501)
        (self.directory / "Old").mkdir()
        (self.directory / "Old" / "CURRENT.md").write_text("old")
        result = json.loads(self.cli("check"))
        self.assertTrue(result["valid"])
        self.assertEqual(result["warnings"], [["archive_review", "A"],
                         ["too_long", "A", "CURRENT.md"], ["unregistered", "Old"]])
        (folder / "HANDOFF.md").symlink_to(self.index)
        result = json.loads(self.cli("context", "A", ok=False))
        self.assertEqual(result, {"errors": [["symlink", "A", "HANDOFF.md"]]})

    @unittest.skipUnless(shutil.which("git"), "requires Git")
    def test_log_window_and_architecture_history(self):
        self.cli("init")
        self.add("A")
        arch = self.directory / "A" / "ARCHITECTURE.md"
        log = self.directory / "A" / "DEV_LOG.md"
        subprocess.run(["git", "init", "--quiet"], cwd=self.root, check=True)
        subprocess.run(["git", "add", "OpenLog"], cwd=self.root, check=True)
        subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.org",
                        "commit", "--quiet", "--no-gpg-sign", "-m", "base"], cwd=self.root,
                       env=dict(os.environ, GIT_COMMITTER_DATE="2001-01-01T00:00:00Z"), check=True)
        arch.touch()  # recent checkout time, old Git revision
        entries = [f"## 2020-01-0{i} 10:00 — item {i}\n" for i in range(6, 0, -1)]
        log.write_text("".join(entries), encoding="utf-8")
        ctx = json.loads(self.cli("context", "A"))
        self.assertEqual(ctx["warnings"], [["architecture_review", "A"]])
        self.assertEqual(ctx["dev_log"], "".join(entries[:2]).rstrip())
        self.assertTrue(ctx["log_more"])
        guard = ("wrapup-check", "request", "--module", "A", "--base", ctx["base"])
        self.assertTrue(json.loads(self.cli(*guard))["wrap"])
        log.write_text("".join(entries[:-1]), encoding="utf-8")
        self.assertFalse(json.loads(self.cli(*guard, ok=False))["wrap"])
        arch.write_text("updated locally")
        self.assertNotIn("warnings", json.loads(self.cli("context", "A")))

    @unittest.skipUnless(shutil.which("git"), "requires Git")
    def test_handoff_snapshot(self):
        def git(*args):
            return subprocess.check_output(["git", "-C", str(self.root), *args], text=True).strip()

        self.cli("init")
        self.add("A")
        self.assertIsNone(json.loads(self.cli("snapshot"))["git"])
        git("init", "--quiet")
        git("symbolic-ref", "HEAD", "refs/heads/work")
        self.assertEqual(json.loads(self.cli("snapshot"))["git"],
                         {"branch": "work", "commit": None, "dirty": True})
        git("add", "OpenLog")
        git("-c", "user.name=Test", "-c", "user.email=test@example.org",
            "commit", "--quiet", "--no-gpg-sign", "-m", "base")
        sha = git("rev-parse", "HEAD")
        self.assertEqual(json.loads(self.cli("snapshot"))["git"],
                         {"branch": "work", "commit": sha, "dirty": False})
        git("checkout", "--quiet", "--detach")
        (self.directory / "A" / "HANDOFF.md").write_text("pending")
        self.assertEqual(json.loads(self.cli("context", "A"))["git"],
                         {"branch": None, "commit": sha, "dirty": True})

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
                self.cli("check", "--index-only")
                self.assertEqual(json.loads(self.cli("check", ok=False))["errors"],
                                 [["invalid_directory", "Combat"]])
                self.cli("init")
                self.assertEqual(self.index.read_bytes(), original.encode())
                self.cli("edit", "Combat", "--status", "done")
                self.assertIn(headers, self.index.read_bytes().decode())
                self.add("CombatUI")
                self.assertEqual(json.loads(self.cli("check", "--index-only"))["format"], "flat")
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
