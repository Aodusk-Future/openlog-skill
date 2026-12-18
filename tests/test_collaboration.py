"""Agent writes, handoff evidence and independent local Git clones."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

CLI = Path(__file__).resolve().parents[1] / "scripts" / "openlog.py"


def git(root, *args):
    return subprocess.check_output(
        ["git", "-C", str(root), "-c", "user.name=Test", "-c", "user.email=test@example.org",
         "-c", "commit.gpgsign=false", *args], text=True).strip()


class Collaboration(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "cloud"
        self.root.mkdir()
        self.cli("init", output=False)
        self.cli("add", "module", "A", "--purpose", "first")
        self.folder = self.root / "OpenLog" / "A"

    def cli(self, *args, root=None, patch=None, ok=True, output=True):
        result = subprocess.run([sys.executable, str(CLI), *args], cwd=root or self.root,
                                text=True, capture_output=True,
                                input=json.dumps(patch) if patch is not None else None)
        self.assertEqual(result.returncode, 0 if ok else 1, (args, result.stdout, result.stderr))
        if output:
            return json.loads(result.stdout)

    def write(self, base, patch, *args, **kwargs):
        return self.cli("write", "A", "request", "--base", base, *args, patch=patch, **kwargs)

    def test_guarded_patch(self):
        log = self.folder / "DEV_LOG.md"
        log.write_bytes(b"# Log\r\n" + b"line\r\n" * 60)
        base = self.cli("context", "A")["base"]
        current = self.folder / "CURRENT.md"
        original = current.read_bytes()
        self.write(base, {"current": "new", "handoff": {"body": "x", "git": "fake"}}, ok=False)
        self.assertEqual(current.read_bytes(), original)
        self.cli("write", "A", "task-completed", "--base", base, patch={"current": "skip"})
        self.assertEqual(current.read_bytes(), original)
        result = self.write(base, {"entry": "## first", "current": "new", "handoff": {"body": "pending"}})
        self.assertEqual(result["written"], ["CURRENT.md", "DEV_LOG.md", "HANDOFF.md"])
        self.assertEqual(log.read_bytes(), b"# Log\r\n## first\r\n" + b"line\r\n" * 60)
        self.assertEqual(self.write(base, {"current": "lost"}, ok=False)["errors"], [["stale", "A"]])
        ctx = self.cli("context", "A")
        self.assertEqual(ctx["current"], "new")
        self.assertIsNone(ctx["handoff_meta"]["git"])
        self.assertIsNone(ctx["handoff_meta"]["verified_commit"])
        self.assertEqual(ctx["handoff_diff"]["relation"], "unknown")
        replacement = {"handoff": {"body": "replacement"}}
        self.write(ctx["base"], replacement, ok=False)
        self.assertEqual(self.cli("context", "A")["handoff"], "pending")
        self.write(ctx["base"], replacement, "--replace-handoff")
        ctx = self.cli("context", "A")
        self.assertEqual(ctx["handoff"], "replacement")
        self.write(ctx["base"], {}, "--close-handoff", ok=False)
        self.assertTrue((self.folder / "HANDOFF.md").exists())
        self.write(ctx["base"], {"current": "absorbed"}, "--close-handoff")
        self.assertFalse((self.folder / "HANDOFF.md").exists())

    def test_competing_writers(self):
        base = self.cli("context", "A")["base"]
        cmd = [sys.executable, str(CLI), "write", "A", "request", "--base", base]
        jobs = [subprocess.Popen(cmd, cwd=self.root, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                 stderr=subprocess.PIPE, text=True) for _ in range(2)]
        for i, job in enumerate(jobs):
            job.stdin.write(json.dumps({"current": f"writer {i}"}) + "\n")
            job.stdin.close()
            job.stdin = None
        outputs = [job.communicate(timeout=15) for job in jobs]
        codes = [job.returncode for job in jobs]
        self.assertEqual(sorted(codes), [0, 1], outputs)
        self.assertEqual(self.cli("context", "A")["current"], f"writer {codes.index(0)}")

    def test_deep_checks(self):
        (self.folder / "CURRENT.md").write_text("## 外部需求 (inbox)\n" + "- request\n" * 6)
        (self.root / "ok.py").touch()
        arch = self.folder / "ARCHITECTURE.md"
        arch.write_text("## 文件清单\n- `ok.py:1`\n- `gone.py:2`\n[ok](CURRENT.md#x) [bad](missing) "
                        "[url](https://example.org/)\n```\n[example](skip)\n```\n")
        os.utime(arch, (1, 1))
        (self.folder / "DEV_LOG.md").write_text("## 2020-01-01 12:00 — change\n" * 5)
        (self.folder / "HANDOFF.md").write_text("# Legacy\n**留于** 2001-01-01 00:00\nold work")
        self.assertNotIn("warnings", self.cli("check"))
        deep = self.cli("check", "--deep")
        self.assertTrue(deep["valid"])
        self.assertCountEqual(deep["warnings"], [
            ["missing_reference", "A", "ARCHITECTURE.md", "gone.py"],
            ["missing_reference", "A", "ARCHITECTURE.md", "missing"],
            ["architecture_review", "A"], ["inbox_overflow", "A"],
            ["handoff_overdue", "A"], ["handoff_metadata_missing", "A"]])
        self.assertFalse(self.cli("check", "--deep", "--strict", ok=False)["valid"])
        self.assertIn("Legacy", self.cli("context", "A")["handoff"])

    def test_bad_handoff_metadata(self):
        header = {"time": "invalid", "git": [], "verified_commit": "not-a-hash"}
        (self.folder / "HANDOFF.md").write_text(json.dumps(header))
        deep = self.cli("check", "--deep")
        self.assertCountEqual([w[0] for w in deep["warnings"]], [
            "handoff_body_missing", "handoff_time_invalid", "handoff_git_invalid",
            "verified_commit_unavailable", "handoff_version"])
        self.assertEqual(self.cli("context", "A")["handoff_diff"]["relation"], "unknown")

    @unittest.skipUnless(shutil.which("git"), "requires Git")
    def test_unmerged_and_offline(self):
        self.repo()
        self.assertEqual(self.cli("preflight", "A")["upstream"], "unknown")
        self.cli("preflight", "A", "--fetch", ok=False)
        current = self.folder / "CURRENT.md"
        git(self.root, "checkout", "-qb", "other")
        current.write_text("other")
        git(self.root, "commit", "-qam", "other")
        git(self.root, "checkout", "-q", "work")
        current.write_text("local")
        git(self.root, "commit", "-qam", "local")
        merge = subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.org",
                                "merge", "other"], cwd=self.root, capture_output=True)
        self.assertEqual(merge.returncode, 1)
        before = current.read_bytes()
        self.assertEqual(self.cli("preflight", "A", ok=False)["errors"], [["unmerged", "A"]])
        self.write(self.cli("context", "A")["base"], {"current": "overwrite"}, ok=False)
        self.assertEqual(current.read_bytes(), before)

    def repo(self):
        git(self.root, "init", "-q")
        git(self.root, "symbolic-ref", "HEAD", "refs/heads/work")
        git(self.root, "add", "OpenLog")
        git(self.root, "commit", "-qm", "base")
        return git(self.root, "rev-parse", "HEAD")

    @unittest.skipUnless(shutil.which("git"), "requires Git")
    def test_handoff_version_comparison(self):
        tested = self.repo()
        git(self.root, "commit", "--allow-empty", "-qm", "later")
        current = git(self.root, "rev-parse", "HEAD")
        base = self.cli("context", "A")["base"]
        handoff = {"environment": "Cloud", "agent": "Codex", "verified": "v1.2",
                   "verified_commit": tested[:10], "deployed": "NAS v1.1", "next_agent": "Mac",
                   "milestone": "M5", "body": "finish tests"}
        self.write(base, {"handoff": {**handoff, "verified_commit": "HEAD"}}, ok=False)
        self.write(base, {"handoff": handoff})
        ctx = self.cli("context", "A")
        meta = ctx["handoff_meta"]
        self.assertEqual(meta["git"], {"commit": current, "branch": "work", "dirty": False})
        self.assertEqual(meta["verified_commit"], tested)
        self.assertEqual(meta["deployed"], "NAS v1.1")
        self.assertEqual(ctx["handoff_diff"]["relation"], "same")
        self.assertEqual(ctx["verified_diff"], {"relation": "ahead", "ahead": 1, "behind": 0})
        git(self.root, "checkout", "-qb", "other", tested)
        ctx = self.cli("context", "A")
        self.assertTrue(ctx["handoff_diff"]["branch_changed"])
        self.assertEqual(ctx["handoff_diff"]["relation"], "behind")
        git(self.root, "commit", "--allow-empty", "-qm", "other work")
        self.assertEqual(self.cli("context", "A")["handoff_diff"]["relation"], "diverged")
        self.assertIn(["handoff_version", "A", "diverged"], self.cli("check", "--deep")["warnings"])

    @unittest.skipUnless(shutil.which("git"), "requires Git")
    def test_commit_event_and_tested_version_are_independent(self):
        tested = self.repo()
        git(self.root, "commit", "--allow-empty", "-qm", "designated")
        designated = git(self.root, "rev-parse", "HEAD")
        self.cli("mode", "commit")
        base = self.cli("context", "A")["base"]
        command = ("write", "A", "commit-completed", "--base", base, "--commit", designated[:10])
        patch = {"handoff": {"body": "retest needed", "verified_commit": tested}}
        self.cli(*command, patch=patch, ok=False)
        self.assertFalse((self.folder / "HANDOFF.md").exists())
        patch["entry"] = "## 2026-01-01 12:00 — designated\n- " + designated
        result = self.cli(*command, patch=patch)
        self.assertEqual(result["commit"], designated)
        ctx = self.cli("context", "A")
        self.assertIn(designated, ctx["dev_log"])
        self.assertEqual(ctx["handoff_meta"]["verified_commit"], tested)
        self.assertEqual(ctx["verified_diff"]["ahead"], 1)

    @unittest.skipUnless(shutil.which("git"), "requires Git")
    def test_two_clones(self):
        self.cli("add", "module", "B", "--purpose", "second")
        tip = self.repo()
        remote = self.root.parent / "remote.git"
        mac = self.root.parent / "mac"
        git(self.root, "clone", "-q", "--bare", ".", str(remote))
        git(self.root, "remote", "add", "origin", str(remote))
        git(self.root, "push", "-qu", "origin", "work")
        git(self.root, "clone", "-q", str(remote), str(mac))
        base = self.cli("context", "A", root=mac)["base"]
        self.assertEqual(self.cli("preflight", "A", root=mac)["relation"], "same")
        (self.folder / "CURRENT.md").write_text("cloud change")
        git(self.root, "commit", "-qam", "cloud change")
        git(self.root, "push", "-q")
        self.assertEqual(self.cli("preflight", "A", root=mac)["source"], "cached")
        report = self.cli("preflight", "A", "--fetch", "--base", base, root=mac, ok=False)
        self.assertEqual(report["errors"], [["upstream_changed", "A", "OpenLog/A/CURRENT.md"]])
        self.assertEqual(report["relation"], "behind")
        self.assertEqual(git(mac, "rev-parse", "HEAD"), tip)
        self.assertFalse(self.cli("wrapup-check", "request", "--module", "A", "--base", base,
                                  root=mac, ok=False)["wrap"])
        self.write(base, {"current": "overwrite"}, root=mac, ok=False)
        b = self.cli("context", "B", root=mac)
        self.cli("write", "B", "request", "--base", b["base"], root=mac, patch={"current": "local B"})
        git(mac, "commit", "-qam", "local B")
        self.assertEqual(self.cli("preflight", "B", root=mac)["relation"], "diverged")
        self.assertEqual(self.cli("preflight", "A", root=mac, ok=False)["relation"], "diverged")
        self.assertNotIn("overwrite", (mac / "OpenLog/A/CURRENT.md").read_text())


if __name__ == "__main__":
    unittest.main()
