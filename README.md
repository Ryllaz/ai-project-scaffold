# AI Project Scaffold

Add an AI assistant to a new or existing project. The harness keeps each user's sessions, memory, and artifacts in `.ai-harness/` and connects your AI client's project instructions and hooks. Your project's README and Git index stay untouched.

## Install

Run from the project root on macOS or Linux with Python 3.9+, `curl`, and `tar`:

```sh
installer=$(curl -fsSL https://raw.githubusercontent.com/Ryllaz/ai-project-scaffold/main/install.sh) && sh -c "$installer"
```

On Windows, open Command Prompt (`cmd.exe`) in the project root. Requires Python 3.9+ on PATH as `python`, `curl.exe`, and `tar.exe`.

```bat
curl.exe -fsSL "https://raw.githubusercontent.com/Ryllaz/ai-project-scaffold/main/install.cmd" -o "%TEMP%\ai-harness-install.cmd" && "%TEMP%\ai-harness-install.cmd"
```

Enter the assistant's role and specialty. Open the project in your AI client, review any hook prompts, and start a chat. For a managed chat with Codex CLI, run the following command (use `python` on Windows):

```sh
python3 .ai-harness/harness.py chat --title "Project planning" -- codex exec --skip-git-repo-check --sandbox workspace-write -
```

## Update

Run from the project root between agent turns. On macOS or Linux, append `-- --check` to preview:

```sh
updater=$(curl -fsSL https://raw.githubusercontent.com/Ryllaz/ai-project-scaffold/main/update.sh) && sh -c "$updater"
```

In Windows Command Prompt, append `--check` to preview:

```bat
curl.exe -fsSL "https://raw.githubusercontent.com/Ryllaz/ai-project-scaffold/main/update.cmd" -o "%TEMP%\ai-harness-update.cmd" && "%TEMP%\ai-harness-update.cmd"
```

Updates preserve the role, local settings, and user data. Conflicting edits stop the update. Before applying changes, the updater prints the path to its recovery ZIP.

## Repository layout

```text
.
├── install.sh / install.cmd  # Install on Unix or Windows
├── update.sh / update.cmd   # Update on Unix or Windows
├── init.py / harness.py    # Run setup or the CLI from this checkout
└── .ai-harness/
    ├── AGENTS.md           # Assistant role and shared instructions
    ├── config.example.yml  # Defaults for local config.yml
    ├── skills/             # Artifact and memory imports
    ├── templates/          # Client hook settings
    ├── tests/              # Harness test suite
    └── users/              # Per-user sessions, memory, and artifacts
```

[Workspace guide](.ai-harness/GUIDE.md) · [Import skills](.ai-harness/skills/INDEX.md)
