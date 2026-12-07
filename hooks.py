"""Project-local chat lifecycle hooks. All conversation data stays in Markdown."""
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
import tempfile

sys.dont_write_bytecode = True
from harness import (ROOT, append, capture_requested_memory, local_preferences, locked,
                     memory_context, start, user_dir, username)

# The two events per client carry the visible prompt and completed response.
CLIENTS = {
    "codex": (".codex/hooks.json", "UserPromptSubmit", "Stop", "last_assistant_message"),
    "claude": (".claude/settings.json", "UserPromptSubmit", "Stop", "last_assistant_message"),
    "gemini": (".gemini/settings.json", "BeforeAgent", "AfterAgent", "prompt_response"),
    "cursor": (".cursor/hooks.json", "beforeSubmitPrompt", "afterAgentResponse", "text"),
}


def install(root, client):
    location, before, after, _ = CLIENTS[client]
    path = root / location
    path.parent.mkdir(exist_ok=True)
    config = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    if client == "cursor":
        config.setdefault("version", 1)
    hooks = config.setdefault("hooks", {})
    script = '"${CLAUDE_PROJECT_DIR}/hooks.py"' if client == "claude" else 'hooks.py'
    command = {"command": f"python3 {script} {client}"}
    handler = command if client == "cursor" else {"hooks": [{"type": "command", **command}]}
    changed = False
    for event in (before, after):
        entries = hooks.setdefault(event, [])
        if handler not in entries:
            entries.append(handler)
            changed = True
    if changed:
        with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", encoding="utf-8", delete=False) as tmp:
            json.dump(config, tmp, ensure_ascii=False, indent=2)
            tmp.write("\n")
        Path(tmp.name).replace(path)


def capture(client, data):
    _, before, after, reply_key = CLIENTS[client]
    event = data.get("hook_event_name")
    if event not in (before, after):
        raise ValueError(f"Unknown hook event {event!r}")
    answer = {"continue": True} if client == "cursor" and event == before else {}
    if os.environ.get("HARNESS_MANAGED") == "1":
        return answer
    external = data.get("conversation_id") if client == "cursor" else data.get("session_id")
    if not isinstance(external, str) or not external:
        raise ValueError("The client did not supply a conversation ID.")
    kind = "user" if event == before else "assistant"
    body = data.get("prompt" if kind == "user" else reply_key)
    if body is None and kind == "assistant" and reply_key in data:
        return answer  # A stopped turn can have no visible assistant message.
    if not isinstance(body, str):
        raise ValueError(f"Event {event} is missing its message text.")
    owner = username(ROOT)
    user = user_dir(ROOT, owner)
    tag = f"{client}-" + sha256(external.encode()).hexdigest()[:20]
    archive = user / "sessions"
    # The same lock covers session discovery, first creation and replay detection.
    with locked(user / ".native-chat.lock", "a+b"):
        file = next(archive.glob(f"*/*_{tag}.md"), None)
        if file is None:
            file = start(user, tag)
        delivery = (data.get("turn_id") or data.get("prompt_id")
                    or data.get("generation_id") or data.get("timestamp"))
        if delivery:
            fingerprint = json.dumps([tag, delivery, kind, body], ensure_ascii=False)
            marker = "<!-- event " + sha256(fingerprint.encode()).hexdigest() + " -->"
            with file.open(encoding="utf-8") as saved:
                recorded = any(line.rstrip("\r\n") == marker for line in saved)
            if not recorded:
                append(file, kind, body + "\n\n" + marker)
        else:
            append(file, kind, body)
    if kind == "user":
        capture_requested_memory(user, file, body)
    if kind == "user" and client != "cursor":
        answer["hookSpecificOutput"] = {
            "hookEventName": before,
            "additionalContext": (
                f"A local hook is recording this chat. Session ID for artifacts: {file.stem}\n"
                f"Archive owner: {json.dumps(owner, ensure_ascii=False)}. "
                "Use this exact owner for harness commands and subagents.\n"
                f"{local_preferences(ROOT)}{memory_context(user, body)}"
            ).rstrip(),
        }
    return answer


if __name__ == "__main__":
    client = sys.argv[1]
    try:
        print(json.dumps(capture(client, json.load(sys.stdin)), ensure_ascii=False))
    except (OSError, EOFError, ValueError) as exc:
        print(f"Could not save the message: {exc}", file=sys.stderr)
        if client == "cursor":
            print(json.dumps({"continue": False, "user_message": str(exc)}))
        sys.exit(2)
