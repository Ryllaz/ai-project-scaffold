import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from urllib.parse import unquote
import re

ROOT = Path(__file__).resolve().parents[1]


class HarnessTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.project = Path(self.tmp.name) / "assistant" / ".ai-harness"
        self.env = dict(os.environ, HARNESS_USER="", USER="", USERNAME="", LOGNAME="")
        result = self.cli(ROOT.parent / "init.py", self.project.parent, data="Music archivist\nZoë\n")
        self.assertEqual(result.returncode, 0, result.stderr)

    def cli(self, script, *args, data="", **env):
        return subprocess.run([sys.executable, script, *args], input=data, text=True,
                              capture_output=True, env={**self.env, **env},
                              cwd=self.project if self.project.exists() else self.tmp.name)

    def run_cli(self, *args, **kwargs):
        result = self.cli(self.project / "harness.py", *args, **kwargs)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.strip()

    def assert_agent_pointers(self, root):
        rules = root / "AGENTS.md"
        self.assertFalse(rules.is_symlink())
        for name in ("CLAUDE.md", "GEMINI.md"):
            entry = root / name
            self.assertTrue(entry.is_file())
            self.assertFalse(entry.is_symlink())
            self.assertFalse(entry.samefile(rules))
            self.assertIn("[AGENTS.md](./AGENTS.md)", entry.read_text())
            self.assertNotIn("<!-- role -->", entry.read_text())
        self.assertFalse((root / "CLAUDE.md").samefile(root / "GEMINI.md"))

    def test_init_and_agent_pointers(self):
        rules = self.project / "AGENTS.md"
        self.assertIn("Music archivist", rules.read_text())
        self.assert_agent_pointers(self.project)
        self.assert_agent_pointers(ROOT)
        self.assertNotEqual(self.cli(ROOT / "init.py", self.project.parent).returncode, 0)
        self.assertIn("archivist", rules.read_text())

    def test_local_preferences_lifecycle(self):
        local = self.project / "config.yml"
        example = self.project / "config.example.yml"
        self.assertEqual(local.read_bytes(), example.read_bytes())
        preferences = "language: uk\nsubagents:\n  model: test-worker\n  reasoning_effort: high\n"
        local.write_text(preferences, encoding="utf-8")
        reinit = self.cli(self.project / "init.py", data="Updated role\n")
        self.assertEqual(reinit.returncode, 0, reinit.stderr)
        self.assertEqual(local.read_text(), preferences)
        child = self.project.parent / "child"
        setup = self.cli(self.project / "init.py", child, "--user", "Alex", data="New role\n")
        self.assertEqual(setup.returncode, 0, setup.stderr)
        self.assertEqual((child / ".ai-harness/config.yml").read_bytes(), example.read_bytes())
        runner = "import sys; print('loaded' if " + repr(preferences.strip()) + " in sys.stdin.read() else 'missing')"
        self.assertEqual(self.run_cli("chat", "--", sys.executable, "-c", runner, data="hello\n"), "loaded")

    def test_user_folders_exist_before_first_session(self):
        for name in ("Zoë", "Ivan"):
            if name == "Ivan":
                self.run_cli("identify", name)
            user, = self.project.glob(f"users/{name}-*")
            for folder in ("sessions", "artifacts", "outbox", "memory"):
                self.assertEqual(list((user / folder).iterdir()), [])
            self.run_cli("start", "First session")
            self.assertEqual(len(list((user / "sessions").iterdir())), 1)
            self.assertEqual(list((user / "artifacts").iterdir()), [])
            self.assertEqual(list((user / "outbox").iterdir()), [])

    def test_sessions_context_and_artifacts(self):
        sid = self.run_cli("start", "Lecture outline")
        self.run_cli("append", sid, "user", data="First line\nSecond line")
        self.run_cli("append", sid, "assistant", data="Unique reply")
        blob = Path(self.tmp.name) / "sheet music (1).bin"
        blob.write_bytes(bytes(range(256)))
        self.run_cli("artifact", sid, blob)
        md, = self.project.glob("users/Zoë*/sessions/*/*.md")
        self.assertEqual(md.parent.name, md.name[:10])
        body = md.read_text()
        link, = re.findall(r'\]\(([^)]*)\)', body)
        saved = md.parent / unquote(link)
        self.assertEqual(saved.read_bytes(), blob.read_bytes())
        self.assertEqual(saved.parent.name, saved.name[:10])
        self.assertIn("First line\nSecond line", body)
        self.assertIn(sid, self.run_cli("context", "--query", "unique"))
        self.assertLessEqual(len(self.run_cli("context", "--session", sid, "--budget", "55")), 55)
        self.assertNotIn(sid, self.run_cli("context", HARNESS_USER="Ivan"))
        self.assertNotEqual(self.cli(self.project / "harness.py", "append", sid, "user",
                                     data="wrong user", HARNESS_USER="Ivan").returncode, 0)

    def test_chat_captures_turns_and_generated_file(self):
        fake = Path(self.tmp.name) / "model.py"
        fake.write_text("import os, sys\nfrom pathlib import Path\n"
                        "p = sys.stdin.read()\n"
                        "assert 'Music archivist' in p\n"
                        "if 'second' in p: assert 'first reply' in p\n"
                        "Path(os.environ['HARNESS_OUTBOX'], 'song.txt').write_text('melody')\n"
                        "print('first reply' if 'second' not in p else 'second reply')\n")
        self.run_cli("chat", "--", sys.executable, fake, data="first\nsecond\n")
        md, = self.project.glob("users/*/sessions/*/*.md")
        self.assertIn("first reply", md.read_text())
        self.assertIn("second reply", md.read_text())
        self.assertEqual(len(list(self.project.glob("users/*/artifacts/*/*song.md"))), 2)

    def test_scoped_recall_and_resume_after_failure(self):
        old = self.run_cli("start", "Previous topic")
        self.run_cli("append", old, "note", data="Earlier key — tuning fork")
        other = self.run_cli("start", "Another topic", HARNESS_USER="Ivan")
        self.run_cli("append", other, "note", data="Another key — SECRET", HARNESS_USER="Ivan")
        current = self.run_cli("start", "Continuation")
        failed = self.cli(self.project / "harness.py", "chat", "--session", current, "--",
                          sys.executable, "-c", "import sys; sys.exit(7)", data="request before failure\n")
        self.assertNotEqual(failed.returncode, 0)
        check = ("import sys; p = sys.stdin.read(); "
                 "assert 'tuning fork' in p and 'request before failure' in p and 'SECRET' not in p; "
                 "print('resumed')")
        self.assertEqual(self.run_cli("chat", "--session", current, "--recall", "key", "--",
                                      sys.executable, "-c", check, data="continue\n"), "resumed")
        body = self.run_cli("context", "--session", current)
        self.assertIn("status 7", body)
        self.assertIn("resumed", body)

    def test_saved_identity_and_overrides(self):
        self.run_cli("identify", "New name")
        first = self.run_cli("start", "Main", USER="os-login")
        second = self.run_cli("--user", "Second", "start", "Additional")
        self.assertIn(first, self.run_cli("context"))
        self.assertNotIn(second, self.run_cli("context"))
        self.assertIn(second, self.run_cli("context", HARNESS_USER="Second"))

    def test_root_workspace_and_in_place_init(self):
        clone = Path(self.tmp.name) / "root" / ".ai-harness"
        clone.mkdir(parents=True)
        shutil.copytree(ROOT / "templates", clone / "templates")
        shutil.copytree(ROOT / "skills", clone / "skills")
        for name in ("update.py", "legacy-hashes.md", "init.py", "connect.py", "harness.py", "hooks.py", "GUIDE.md", ".gitignore", "AGENTS.md",
                     "GEMINI.md", "CLAUDE.md", "config.example.yml"):
            shutil.copy2(ROOT / name, clone / name, follow_symlinks=False)
        # Recreate both entry points produced by previous scaffold versions.
        for name in ("CLAUDE.md", "GEMINI.md"):
            (clone / name).unlink()
        try:
            (clone / "CLAUDE.md").symlink_to("AGENTS.md")
        except OSError:
            (clone / "CLAUDE.md").write_text("AGENTS.md")
        (clone / "GEMINI.md").write_text("@AGENTS.md\n")
        sid = self.cli(clone / "harness.py", "start", "Before", USER="tester")
        self.assertEqual(sid.returncode, 0, sid.stderr)
        result = self.cli(clone / "init.py", data="Architect\n", USER="tester")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assert_agent_pointers(clone)
        self.assertIn("Architect", (clone / "AGENTS.md").read_text())
        self.assertIn(sid.stdout.strip(), self.cli(clone / "harness.py", "context", USER="tester").stdout)
        self.assertFalse((clone / "template").exists())

    def test_memory_persists_across_sessions_and_stays_with_its_owner(self):
        sid = self.run_cli("start", "Design decision")
        fact = "Use amber for the calendar."
        saved = self.project / self.run_cli("remember", sid, "--title", "Calendar colors",
                                            "--inferred", data=fact)
        self.assertEqual(saved.parent.name, saved.name[:10])
        self.assertEqual(saved.suffix, ".md")
        self.assertIn(fact, saved.read_text())
        self.assertIn("inferred", saved.read_text())
        self.assertIn(sid, saved.read_text())
        replacement = "Use indigo for the calendar."
        next_sid = self.run_cli("start", "New conversation")
        again = self.project / self.run_cli("remember", next_sid, "--title", "Calendar colors",
                                            data=replacement)
        self.assertEqual(again, saved)
        found = self.run_cli("recall", "--query", "CALENDAR")
        self.assertIn(replacement, found)
        self.assertNotIn("amber", found)
        self.assertEqual(self.run_cli("recall", HARNESS_USER="Elsewhere"), "")
        self.assertLessEqual(len(self.run_cli("recall", "--budget", "20")), 20)
        self.assertNotEqual(self.cli(self.project / "harness.py", "remember", sid, data="private",
                                     HARNESS_USER="Elsewhere").returncode, 0)
        check = "import sys; print('found' if 'Use indigo for the calendar.' in sys.stdin.read() else 'missing')"
        self.assertEqual(self.run_cli("chat", "--", sys.executable, "-c", check,
                                      data="Which color for the calendar?\n"), "found")

    def test_tool_free_model_can_select_memories(self):
        runner = Path(self.tmp.name) / "text_model.py"
        runner.write_text("import json, sys\n"
                          "prompt = sys.stdin.read()\n"
                          "assert 'HARNESS_MEMORY ' in prompt\n"
                          "if prompt.endswith('dark themes work best for me\\n'):\n"
                          "    print('HARNESS_MEMORY ' + json.dumps([dict(title='Theme', "
                          "body='Use dark themes.', origin='inferred')]))\n"
                          "    print('Understood.')\n"
                          "else:\n"
                          "    assert 'Use dark themes.' in prompt\n"
                          "    print('Dark.')\n")
        self.assertEqual(self.run_cli("chat", "--", sys.executable, runner,
                                      data="dark themes work best for me\n"), "Understood.")
        self.assertEqual(self.run_cli("chat", "--", sys.executable, runner,
                                      data="Which theme?\n"), "Dark.")
        note, = self.project.glob("users/*/memory/*/*.md")
        self.assertIn("inferred", note.read_text())
        for log in self.project.glob("users/*/sessions/*/*.md"):
            self.assertNotIn("HARNESS_MEMORY", log.read_text())

    def test_explicit_memory_saved_without_a_model(self):
        sid = self.run_cli("start", "Explicit")
        for _ in range(2):
            self.run_cli("append", sid, "user", data="Remember: Use daylight for previews.")
        self.run_cli("append", sid, "assistant", data="Remember: This is a quote.")
        note, = self.project.glob("users/*/memory/*/*.md")
        self.assertIn("Use daylight for previews.", note.read_text())
        self.assertIn("requested", note.read_text())
        self.assertNotIn("quote", self.run_cli("recall"))

    def test_text_archive(self):
        sid = self.run_cli("start", "Archive")
        for name, raw, expected in [
            ("notes.txt", "Note".encode(), "Note"),
            ("records.json", b'{"value": 42}', '{"value": 42}'),
            ("utf16", "Text in UTF-16".encode("utf-16"), "Text in UTF-16"),
            ("plain", b"hello", "hello"),
            ("already.md", b"# Heading\n", "# Heading"),
        ]:
            src = Path(self.tmp.name) / name
            src.write_bytes(raw)
            saved = self.project / self.run_cli("artifact", sid, src)
            self.assertEqual(saved.suffix, ".md")
            self.assertIn(expected, saved.read_text(encoding="utf-8"))
            self.assertEqual(raw, src.read_bytes())
        pdf = Path(self.tmp.name) / "report.pdf"
        pdf.write_bytes(b"%PDF-1.4\n%%EOF\n")
        saved = self.project / self.run_cli("artifact", sid, pdf)
        self.assertEqual(saved.suffix, ".pdf")
        self.assertEqual(saved.read_bytes(), pdf.read_bytes())
        profiles = [p for p in (self.project / ".harness").rglob("*") if p.is_file() and p.name != ".gitkeep"]
        self.assertEqual(len(profiles), 1)
        self.assertEqual(profiles[0].suffix, ".md")
        self.assertEqual(profiles[0].name[:10], profiles[0].parent.name)
        self.assertIn("Zoë", profiles[0].read_text())

    def test_existing_profile_and_non_utf8_attachment(self):
        profile, = (self.project / ".harness").rglob("*.md")
        legacy = self.project / ".harness" / f"user-{profile.parent.parent.name}.txt"
        profile.rename(legacy)
        sid = self.run_cli("start", "Legacy workspace", USER="another login")
        self.assertFalse(legacy.exists())
        self.assertTrue(list(self.project.glob("users/Zoë*/sessions/*/*.md")))
        source = Path(self.tmp.name) / "old.txt"
        source.write_bytes("Ticket €5".encode("cp1251"))
        archived = self.project / self.run_cli("artifact", sid, source, "--encoding", "cp1251")
        self.assertEqual(archived.suffix, ".md")
        self.assertEqual(archived.read_text(encoding="utf-8"), "Ticket €5")

    def test_web_import(self):
        source = Path(self.tmp.name) / "chat.md"
        source.write_text("# Conversation\n\n**Me**\n\nHello\n")
        attachment = Path(self.tmp.name) / "idea.md"
        attachment.write_text("# Idea")
        sid = self.run_cli("import", source, attachment)
        self.assertIn(source.read_text().strip(), self.run_cli("context", "--session", sid))
        self.assertEqual(len(list(self.project.glob("users/*/artifacts/*/*.md"))), 1)
