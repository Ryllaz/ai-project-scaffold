from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import tarfile
import tempfile
import unittest
import zipfile


ROOT = Path(__file__).resolve().parents[1]


class InstallTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        self.project = root / "my assistant"
        self.project.mkdir()
        self.workspace = self.project / ".ai-harness"
        self.archive = root / "template.tar.gz"
        with tarfile.open(self.archive, "w:gz") as archive:
            for name in ("update.py", "legacy-hashes.md", "init.py", "templates", "skills", "connect.py", "hooks.py", "harness.py", "AGENTS.md", "CLAUDE.md", "GEMINI.md", "GUIDE.md",
                         "config.example.yml"):
                archive.add(ROOT / name, arcname=f"scaffold-main/.ai-harness/{name}")
            archive.add(ROOT.parent / ".gitignore", arcname="scaffold-main/.gitignore")
            archive.add(ROOT.parent / "README.md", arcname="scaffold-main/README.md")
        curl = root / "curl"
        curl.write_text('#!/bin/sh\ncp "$TEST_ARCHIVE" "$4"\n', encoding="utf-8")
        curl.chmod(0o755)
        self.env = dict(os.environ, PATH=f"{root}:{os.environ['PATH']}",
                        TEST_ARCHIVE=str(self.archive), HARNESS_USER="Alex")

    def install(self, role="Music archivist\n"):
        return subprocess.run(["sh", str(ROOT.parent / "install.sh")], cwd=self.project,
                              env=self.env, input=role, capture_output=True, text=True)

    def update(self, *args):
        return subprocess.run(["sh", str(ROOT.parent / "update.sh"), *args], cwd=self.project,
                              env=self.env, capture_output=True, text=True)

    def newer_archive(self):
        extracted = self.archive.parent / "upstream"
        with tarfile.open(self.archive) as archive:
            archive.extractall(extracted)
        source = extracted / "scaffold-main" / ".ai-harness"
        for name in ("harness.py", "AGENTS.md"):
            with (source / name).open("a") as file:
                file.write("\n# Next release\n")
        template = source / "templates/codex.json"
        template.write_text(template.read_text().replace("exec python3", "exec env python3"))
        with tarfile.open(self.archive, "w:gz") as archive:
            archive.add(source.parent, arcname="scaffold-main")
        return source

    def seed_legacy_ignore(self, extra=b""):
        rules = b"/config.yml\n/users/*\n/.harness/*\n"
        path = self.workspace / ".gitignore"
        path.write_bytes(rules.replace(b"\n", b"\r\n") + extra)
        receipt = self.workspace / "template-state.md"
        entry = f"{sha256(rules).hexdigest()}  .gitignore\n".encode()
        receipt.write_bytes(receipt.read_bytes().replace(b"\n```\n", b"\n" + entry + b"```\n"))
        return path

    def test_update_preserves_data_and_is_repeatable(self):
        self.assertEqual(self.install().returncode, 0)
        ignore = self.seed_legacy_ignore()
        original_ignore = ignore.read_bytes()
        rules_path = self.workspace / "AGENTS.md"
        rules_path.write_bytes(rules_path.read_bytes().replace(b"\n", b"\r\n"))
        source = self.newer_archive()
        protected = {}
        for name in (".ai-harness/users/A/sessions/a.md", ".ai-harness/users/B/memory/b.md",
                     ".ai-harness/users/B/artifacts/data.bin", ".ai-harness/.harness/profiles/B/profile.md",
                     ".ai-harness/config.yml", ".ai-harness/skills/personal/SKILL.md", ".git/index", "README.md"):
            p = self.project / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b"private data" if p.suffix != ".bin" else bytes(range(256)))
            protected[p] = p.read_bytes()
        guide = self.workspace / "GUIDE.md"
        guide.write_text("My local guide")
        protected[guide] = guide.read_bytes()
        settings = self.project / ".codex/hooks.json"
        config = json.loads(settings.read_text())
        custom = {"hooks": [{"type": "command", "command": "echo existing"}]}
        config["hooks"]["Stop"].insert(0, custom)
        settings.write_text(json.dumps(config))
        original = (self.workspace / "harness.py").read_bytes()
        preview = self.update("--check")
        self.assertEqual(preview.returncode, 0, preview.stderr)
        self.assertIn("Would update: .ai-harness/harness.py", preview.stdout)
        self.assertIn("Would remove: .ai-harness/.gitignore", preview.stdout)
        self.assertEqual(ignore.read_bytes(), original_ignore)
        self.assertEqual((self.workspace / "harness.py").read_bytes(), original)
        self.assertFalse((self.workspace / ".harness/updates").exists())
        applied = self.update()
        self.assertEqual(applied.returncode, 0, applied.stderr)
        self.assertFalse(ignore.exists())
        self.assertEqual((self.workspace / "harness.py").read_bytes(), (source / "harness.py").read_bytes())
        rules = (self.workspace / "AGENTS.md").read_text()
        self.assertIn("Music archivist", rules)
        self.assertIn(b"<!-- role -->\r\nMusic archivist\r\n<!-- /role -->", rules_path.read_bytes())
        self.assertIn("# Next release", rules)
        expected = json.loads((source / "templates/codex.json").read_text())["hooks"]["Stop"]
        self.assertEqual(json.loads(settings.read_text())["hooks"]["Stop"], [custom, *expected])
        for path, data in protected.items():
            self.assertEqual(path.read_bytes(), data)
        backups = self.workspace / ".harness/updates"
        archive, = backups.rglob("*.zip")
        with zipfile.ZipFile(archive) as saved:
            self.assertEqual(saved.read("before/.ai-harness/harness.py"), original)
            self.assertEqual(saved.read("before/.ai-harness/.gitignore"), original_ignore)
            self.assertNotIn("before/.ai-harness/config.yml", saved.namelist())
        again = self.update()
        self.assertEqual(again.returncode, 0, again.stderr)
        self.assertNotIn("Planned:", again.stdout)
        self.assertFalse(ignore.exists())
        self.assertEqual(list(backups.rglob("*.zip")), [archive])

    def test_update_keeps_custom_ignore_rules(self):
        self.assertEqual(self.install().returncode, 0)
        ignore = self.seed_legacy_ignore(extra=b"/personal/\n")
        original = ignore.read_bytes()
        applied = self.update()
        self.assertEqual(applied.returncode, 0, applied.stderr)
        self.assertIn("Keeping local edits: .ai-harness/.gitignore", applied.stdout)
        self.assertEqual(ignore.read_bytes(), original)

    def test_update_conflict_keeps_original_workspace(self):
        self.assertEqual(self.install().returncode, 0)
        self.newer_archive()
        runtime = self.workspace / "harness.py"
        runtime.write_text("# local edit")
        baseline = {p: p.read_bytes() for p in self.project.rglob("*") if p.is_file()}
        for args in (("--check",), ()):
            result = self.update(*args)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(".ai-harness/harness.py", result.stderr)
            self.assertEqual({p: p.read_bytes() for p in self.project.rglob("*") if p.is_file()}, baseline)

    def test_failed_write_rolls_back_runtime_and_client_changes(self):
        self.assertEqual(self.install().returncode, 0)
        ignore = self.seed_legacy_ignore()
        source = self.newer_archive()
        baseline = {p: p.read_bytes() for p in self.project.rglob("*") if p.is_file()}
        script = """
import sys
from pathlib import Path
sys.path.insert(0, sys.argv.pop())
import connect, update
write = connect.write_file
def fail_on_rules(path, data):
    if path == Path.cwd() / ".ai-harness/AGENTS.md":
        raise OSError("simulated write failure")
    write(path, data)
connect.write_file = fail_on_rules
update.main()
"""
        result = subprocess.run(["python3", "-B", "-c", script, str(source)], cwd=self.project,
                                env=self.env, text=True, capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("simulated write failure", result.stderr)
        for path, content in baseline.items():
            self.assertEqual(path.read_bytes(), content)
        self.assertEqual(self.update().returncode, 0)
        self.assertFalse(ignore.exists())

    def test_update_requires_an_installation(self):
        self.assertNotEqual(self.update().returncode, 0)
        self.assertEqual(list(self.project.iterdir()), [])

    def test_installs_and_personalizes_without_git(self):
        result = self.install()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse((self.project / "README.md").exists())
        for name in ("AGENTS.md", "CLAUDE.md", "GEMINI.md"):
            self.assertIn("./.ai-harness/AGENTS.md", (self.project / name).read_text())
        self.assertFalse((self.workspace / "README.md").exists())
        self.assertFalse((self.project / ".gitignore").exists())
        self.assertFalse((self.workspace / ".gitignore").exists())
        self.assertTrue((self.project / ".codex/hooks.json").is_file())
        self.assertIn("Music archivist", (self.workspace / "AGENTS.md").read_text())
        self.assertEqual((self.workspace / "config.yml").read_bytes(),
                         (self.workspace / "config.example.yml").read_bytes())
        self.assertEqual(list(self.project.glob(".scaffold-install.*")), [])

    def check_skills(self):
        for name in ("harness-import-artifact", "harness-import-memory"):
            canonical = self.workspace / "skills" / name / "SKILL.md"
            self.assertEqual(canonical.read_bytes(), (ROOT / "skills" / name / "SKILL.md").read_bytes())
            for client in (".agents", ".claude"):
                entry = self.project / client / "skills" / name
                self.assertFalse(entry.readlink().is_absolute())
                self.assertTrue((entry / "SKILL.md").samefile(canonical))

    def test_installs_discoverable_skills(self):
        self.assertEqual(self.install().returncode, 0)
        self.assertEqual(self.install(role="").returncode, 0)
        expected = {"harness-import-artifact", "harness-import-memory"}
        for directory in (self.workspace / "skills", self.project / ".agents/skills", self.project / ".claude/skills"):
            self.assertEqual({path.name for path in directory.iterdir() if path.is_dir()}, expected)
        self.check_skills()

    def test_documented_imports_in_installed_project(self):
        self.assertEqual(self.install().returncode, 0)
        cli = ["python3", ".ai-harness/harness.py", "--user", "Alex"]
        def run(*args):
            return subprocess.check_output([*cli, *args], cwd=self.project, text=True).strip()

        sid = run("start", "Design review")
        source = self.project / "report (final).pdf"
        source.write_bytes(b"%PDF-1.4\x00")
        note = self.project / "review.md"
        note.write_text("Use millimetres for board dimensions.")
        env = dict(self.env, owner="Alex", sid=sid, source=str(source), note=str(note),
                   topic="Board dimensions")

        def examples(skill):
            text = (self.workspace / "skills" / f"harness-import-{skill}" / "SKILL.md").read_text()
            return [subprocess.check_output(["sh", "-ec", cmd], env=env, cwd=self.project, text=True).strip()
                    for cmd in re.findall(r"```sh\n(.*?)\n```", text, re.S)]

        archived, = examples("artifact")
        saved = self.project / archived
        self.assertEqual(saved.read_bytes(), source.read_bytes())
        self.assertEqual(saved.parent.parent.name, "artifacts")
        self.assertTrue(saved.name.startswith(saved.parent.name))
        self.assertIn(".pdf", run("context", "--session", sid))
        memory, = examples("memory")
        self.assertEqual((self.project / memory).parent.parent.name, "memory")
        self.assertIn(note.read_text(), run("recall", "--session", sid, "--query", "dimensions"))

    def test_preserves_existing_git_directory(self):
        metadata = self.project / ".git"
        metadata.mkdir()
        index = metadata / "index"
        index.write_bytes(b"existing index")
        result = self.install()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(index.read_bytes(), b"existing index")
        self.assertEqual(list(metadata.iterdir()), [index])

    def test_preserves_worktree_pointer(self):
        pointer = self.project / ".git"
        pointer.write_text("gitdir: ../my-repo/worktrees/assistant\n")
        result = self.install()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(pointer.read_text(), "gitdir: ../my-repo/worktrees/assistant\n")

    def test_preserves_existing_project_files(self):
        files = ("README.md", ".gitignore", ".env", "harness.py",
                 "src/main.py", "users/alex/notes.md")
        for name in files:
            path = self.project / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(f"original {name}\r\n".encode())
        result = self.install()
        self.assertEqual(result.returncode, 0, result.stderr)
        for name in files:
            self.assertEqual((self.project / name).read_bytes(), f"original {name}\r\n".encode())
        self.assertTrue(self.workspace.is_dir())

    def test_connect_and_reconnect(self):
        agents = self.project / "AGENTS.md"
        original = b"# Existing project\r\nKeep my convention.\r\n"
        agents.write_bytes(original)
        codex = self.project / ".codex/hooks.json"
        codex.parent.mkdir()
        custom = {"hooks": [{"type": "command", "command": "echo existing"}]}
        codex.write_text(json.dumps({"description": "custom", "hooks": {"Stop": [custom]}}))
        self.assertEqual(self.install().returncode, 0)
        self.assertTrue(agents.read_bytes().startswith(original))
        self.assertEqual(agents.read_bytes().count(b"<!-- ai-harness -->"), 1)
        config = json.loads(codex.read_text())
        self.assertEqual(config["description"], "custom")
        self.assertEqual(config["hooks"]["Stop"][0], custom)
        self.assertEqual(len(config["hooks"]["Stop"]), 2)
        files = {f: (f.read_bytes(), f.stat().st_mtime_ns) for f in self.project.rglob("*") if f.is_file()}
        result = self.install(role="")
        self.assertEqual(result.returncode, 0, result.stderr)
        for path, state in files.items():
            self.assertEqual((path.read_bytes(), path.stat().st_mtime_ns), state)

    def test_rejects_invalid_settings_before_installing(self):
        settings = self.project / ".gemini/settings.json"
        settings.parent.mkdir()
        settings.write_bytes(b'{"hooks":{"AfterAgent":42}}')
        result = self.install()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(".gemini/settings.json", result.stderr)
        self.assertEqual(settings.read_bytes(), b'{"hooks":{"AfterAgent":42}}')
        self.assertEqual(list(self.project.iterdir()), [settings.parent])

    def test_connects_previous_layout_without_reinitializing(self):
        self.workspace.mkdir()
        for name in ("hooks.py", "init.py", "AGENTS.md", "config.yml"):
            (self.workspace / name).write_text("existing contents")
        result = self.install(role="")
        self.assertEqual(result.returncode, 0, result.stderr)
        for name in ("hooks.py", "init.py", "config.yml"):
            self.assertEqual((self.workspace / name).read_text(), "existing contents")
        self.assertTrue((self.workspace / "AGENTS.md").read_text().startswith("existing contents"))
        self.assertIn("(skills/INDEX.md)", (self.workspace / "AGENTS.md").read_text())
        self.check_skills()
        for name in ("CLAUDE.md", "GEMINI.md"):
            self.assertIn("@./.ai-harness/AGENTS.md", (self.project / name).read_text())

    def test_keeps_customized_hook_inside_existing_group(self):
        path = self.project / ".claude/settings.json"
        path.parent.mkdir()
        config = json.loads((ROOT / "templates/claude.json").read_text())
        group = config["hooks"]["Stop"][0]["hooks"]
        group[0]["timeout"] = 42
        group.append({"type": "command", "command": "echo custom"})
        path.write_text(json.dumps(config))
        before = path.read_bytes()
        self.assertEqual(self.install().returncode, 0)
        self.assertEqual(path.read_bytes(), before)

    def test_existing_lowercase_instructions(self):
        lower = self.project / "agents.md"
        lower.write_text("Existing lowercase rules.")
        self.assertEqual(self.install().returncode, 0)
        self.assertTrue(lower.read_text().startswith("Existing lowercase rules."))
        self.assertIn("./.ai-harness/AGENTS.md", lower.read_text())
        canonical = self.project / "AGENTS.md"
        if not lower.samefile(canonical):
            self.assertIn("./agents.md", canonical.read_text())

    def test_reserved_directory_and_symlink_are_preserved(self):
        self.workspace.mkdir()
        self.assertNotEqual(self.install().returncode, 0)
        self.assertEqual(list(self.workspace.iterdir()), [])
        self.workspace.rmdir()
        self.workspace.symlink_to("missing-target")
        self.assertNotEqual(self.install().returncode, 0)
        self.assertTrue(self.workspace.is_symlink())
        self.assertFalse((self.project / "missing-target").exists())

    def test_broken_archive_leaves_folder_empty(self):
        self.archive.write_bytes(b"incomplete")
        self.assertNotEqual(self.install().returncode, 0)
        self.assertEqual(list(self.project.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
