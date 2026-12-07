import os
from pathlib import Path
import subprocess
import tarfile
import tempfile
import unittest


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
            for name in ("init.py", "hooks.py", "harness.py", "AGENTS.md", "GUIDE.md",
                         ".gitignore", "config.example.yml"):
                archive.add(ROOT / name, arcname=f"scaffold-main/.ai-harness/{name}")
            archive.add(ROOT.parent / "README.md", arcname="scaffold-main/README.md")
        curl = root / "curl"
        curl.write_text('#!/bin/sh\ncp "$TEST_ARCHIVE" "$4"\n', encoding="utf-8")
        curl.chmod(0o755)
        self.env = dict(os.environ, PATH=f"{root}:{os.environ['PATH']}",
                        TEST_ARCHIVE=str(self.archive), HARNESS_USER="Alex")

    def install(self, role="Music archivist\n"):
        return subprocess.run(["sh", str(ROOT.parent / "install.sh")], cwd=self.project,
                              env=self.env, input=role, capture_output=True, text=True)

    def test_installs_and_personalizes_without_git(self):
        result = self.install()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(list(self.project.iterdir()), [self.workspace])
        self.assertFalse((self.workspace / "README.md").exists())
        self.assertTrue((self.workspace / ".gitignore").is_file())
        self.assertTrue((self.workspace / ".codex/hooks.json").is_file())
        self.assertIn("Music archivist", (self.workspace / "AGENTS.md").read_text())
        self.assertEqual((self.workspace / "config.yml").read_bytes(),
                         (self.workspace / "config.example.yml").read_bytes())
        self.assertEqual(list(self.project.glob(".scaffold-install.*")), [])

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
        files = ("README.md", "AGENTS.md", ".gitignore", ".env", "harness.py",
                 "src/main.py", ".codex/hooks.json", "users/alex/notes.md")
        for name in files:
            path = self.project / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(f"original {name}\r\n".encode())
        result = self.install()
        self.assertEqual(result.returncode, 0, result.stderr)
        for name in files:
            self.assertEqual((self.project / name).read_bytes(), f"original {name}\r\n".encode())
        self.assertEqual({p.name for p in self.project.iterdir()},
                         {Path(name).parts[0] for name in files} | {".ai-harness"})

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
