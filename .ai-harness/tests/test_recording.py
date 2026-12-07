from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]


class RecordingTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "space with spaces"
        self.env = dict(os.environ, HARNESS_MANAGED="", HARNESS_USER="test")
        subprocess.run([sys.executable, ROOT / "init.py", self.root], env=self.env,
                       input=b"tester\n", capture_output=True, check=True)
        self.root = self.root / ".ai-harness"
        self.cli = [sys.executable, self.root / "harness.py"]

    def test_killed_chat_retains_partial_reply(self):
        child = ("import sys,time; sys.stdin.read(); "
                 "sys.stdout.write('partial output'); sys.stdout.flush(); time.sleep(6)")
        p = subprocess.Popen(self.cli + ["chat", "--", sys.executable, "-c", child],
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             stderr=subprocess.DEVNULL, env=self.env)
        try:
            p.stdin.write("question\n".encode())
            p.stdin.close()
            deadline = time.monotonic() + 3
            while time.monotonic() < deadline:
                files = list(self.root.glob("users/*/sessions/*/*.md"))
                if files and "partial output" in files[0].read_text():
                    break
                time.sleep(.03)
            p.kill()
            p.wait(timeout=3)
            file, = self.root.glob("users/*/sessions/*/*.md")
            body = file.read_text()
            self.assertLess(body.index("question"), body.index("partial output"))
            self.assertEqual(body.count("## assistant ·"), 1)
        finally:
            p.kill()
            p.wait()
            p.stdout.close()

    def test_native_events(self):
        for client, config, before, after, reply_key in (
            ("codex", ".codex/hooks.json", "UserPromptSubmit", "Stop", "last_assistant_message"),
            ("claude", ".claude/settings.json", "UserPromptSubmit", "Stop", "last_assistant_message"),
            ("gemini", ".gemini/settings.json", "BeforeAgent", "AfterAgent", "prompt_response"),
            ("cursor", ".cursor/hooks.json", "beforeSubmitPrompt", "afterAgentResponse", "text"),
        ):
            with self.subTest(client=client):
                hooks = json.loads((self.root.parent / config).read_text())["hooks"]
                for number in (1, 2):
                    for event, field, body in [(before, "prompt", "same message"), (after, reply_key, "reply")]:
                        match = hooks[event][0]
                        command = match.get("hooks", [match])[0]["command"]
                        session_key = "conversation_id" if client == "cursor" else "session_id"
                        id_key = {"codex": "turn_id", "claude": "prompt_id",
                                  "gemini": "timestamp", "cursor": "generation_id"}[client]
                        payload = {session_key: "chat", id_key: str(number),
                                   "hook_event_name": event, field: body}
                        for _ in range(2):
                            cwd = self.root if client == "codex" else self.root.parent
                            result = subprocess.run(command, cwd=cwd, shell=True,
                                                    env=dict(self.env, CLAUDE_PROJECT_DIR=str(self.root.parent),
                                                             GEMINI_PROJECT_DIR=str(self.root.parent)),
                                                    input=json.dumps(payload), text=True, capture_output=True)
                            self.assertEqual(result.returncode, 0, result.stderr)
                            json.loads(result.stdout)
                files = list(self.root.glob(f"users/*/sessions/*/*{client}*.md"))
                self.assertEqual(len(files), 1)
                log = files[0].read_text()
                self.assertEqual(log.count("## user ·"), 2)
                self.assertEqual(log.count("## assistant ·"), 2)
                self.assertLess(log.index("same message"), log.index("reply"))

    def test_native_prompt_includes_current_local_preferences(self):
        settings = self.root / "config.yml"
        data = json.dumps({"session_id": "local", "turn_id": "1",
                           "hook_event_name": "UserPromptSubmit", "prompt": "hello"})
        for language in ("uk", "de"):
            settings.write_text(f"language: {language}\nsubagents:\n  reasoning_effort: high\n")
            result = subprocess.run([sys.executable, self.root / "hooks.py", "codex"],
                                    env=self.env, input=data, text=True, capture_output=True, check=True)
            context = json.loads(result.stdout)["hookSpecificOutput"]["additionalContext"]
            self.assertIn(settings.read_text().strip(), context)
        journal, = self.root.glob("users/*/sessions/*/*.md")
        self.assertNotIn("reasoning_effort", journal.read_text())

    def test_native_memory_capture_and_later_lookup(self):
        def submit(session, prompt):
            payload = dict(session_id=session, turn_id="first", hook_event_name="UserPromptSubmit",
                           prompt=prompt)
            result = subprocess.run([sys.executable, self.root / "hooks.py", "codex"], env=self.env,
                                    input=json.dumps(payload), text=True, capture_output=True, check=True)
            return json.loads(result.stdout)["hookSpecificOutput"]["additionalContext"]

        for _ in range(2):
            submit("initial", "Remember: My display uses the saffron palette.")
        note, = self.root.glob("users/*/memory/*/*.md")
        self.assertIn("requested", note.read_text())
        self.assertIn("saffron", submit("later", "Which display palette?"))
        self.assertNotIn("saffron", submit("unrelated", "astronomy"))

    def test_concurrent_native_replay_and_managed_hook(self):
        payload = json.dumps({"session_id": "parallel", "turn_id": "turn",
                              "hook_event_name": "UserPromptSubmit", "prompt": "one delivery"})

        def submit(env):
            return subprocess.run([sys.executable, self.root / "hooks.py", "codex"],
                                  env=env, input=payload, text=True, capture_output=True, check=True)

        submit(dict(self.env, HARNESS_MANAGED="1"))
        self.assertEqual(list(self.root.glob("users/*/sessions/*/*.md")), [])
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(submit, [self.env] * 8))
        file, = self.root.glob("users/*/sessions/*/*.md")
        self.assertEqual(file.read_text().count("one delivery"), 1)

    def test_parallel_users_keep_separate_memories_and_sessions(self):
        # Both users share the OS login, sanitized directory label and client session ID.
        people = {"Alex Li": "indigo", "Alex-Li": "amber"}
        def submit(person, turn, prompt):
            payload = dict(session_id="shared-client-id", turn_id=turn,
                           hook_event_name="UserPromptSubmit", prompt=prompt)
            result = subprocess.run([sys.executable, self.root / "hooks.py", "codex"],
                                    env=dict(self.env, HARNESS_USER=person, HARNESS_MULTI_USER="1"),
                                    input=json.dumps(payload), text=True, capture_output=True, check=True)
            return json.loads(result.stdout)["hookSpecificOutput"]["additionalContext"]

        def store(person):
            color = people[person]
            submit(person, "one", f"Remember: My calendar uses {color}.")
            journal, = [p for p in self.root.glob("users/*/sessions/*/*.md")
                        if f"uses {color}." in p.read_text()]
            subprocess.run(self.cli + ["--user", person, "remember", journal.stem,
                                       "--inferred", "--title", "Calendar"],
                           input=f"Choose {color} for calendar entries.", text=True,
                           env=self.env, capture_output=True, check=True)
            return journal

        with ThreadPoolExecutor(max_workers=2) as pool:
            journals = dict(zip(people, pool.map(store, people)))
        for person, color in people.items():
            other, = people.keys() - {person}
            scoped = submit(person, "two", "Which calendar color should I use?")
            self.assertIn(f"Choose {color}", scoped)
            self.assertNotIn(people[other], scoped)
            self.assertIn(json.dumps(person), scoped)
            for command in (["recall", "--session", journals[other].stem],
                            ["remember", journals[other].stem, "--title", "Calendar"]):
                result = subprocess.run(self.cli + ["--user", person, *command],
                                        env=self.env, text=True, input="wrong owner", capture_output=True)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("Session not found for this user", result.stderr)
            own = subprocess.check_output(self.cli + ["--user", person, "recall",
                                                      "--session", journals[person].stem],
                                          text=True, env=self.env)
            self.assertIn(color, own)
            self.assertNotIn(people[other], own)
            self.assertNotIn("wrong owner", own)

    def test_shared_login_requires_identity_before_memory_lookup(self):
        shared = dict(self.env, HARNESS_MULTI_USER="1", HARNESS_USER="")
        result = subprocess.run(self.cli + ["recall"], text=True, env=shared, capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("HARNESS_USER", result.stderr)
        self.assertEqual(result.stdout, "")
        scoped = subprocess.run(self.cli + ["--user", "Alex", "start", "Calendar"],
                                text=True, env=shared, capture_output=True)
        self.assertEqual(scoped.returncode, 0, scoped.stderr)

    def test_write_error_prevents_model_launch(self):
        # A missing journal after the first turn must be reported on the next input.
        marker = self.root.parent / "model-ran-twice"
        runner = ("from pathlib import Path; import sys; sys.stdin.read(); "
                  "p=Path('model-ran-twice'); p.write_text(p.read_text()+'x' if p.exists() else 'x'); "
                  "print('ready', flush=True)")
        p = subprocess.Popen(self.cli + ["chat", "--", sys.executable, "-c", runner],
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             text=True, env=self.env)
        try:
            p.stdin.write("first\n")
            p.stdin.flush()
            self.assertEqual(p.stdout.readline().strip(), "ready")
            file, = self.root.glob("users/*/sessions/*/*.md")
            file.rename(file.with_suffix(".bak"))
            _, errors = p.communicate("second\n", timeout=5)
            self.assertNotEqual(p.returncode, 0)
            self.assertIn(file.name, errors)
            self.assertEqual(marker.read_text(), "x")
        finally:
            p.kill()
            p.wait()
