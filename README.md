# AI Project Scaffold

Add an AI assistant to a new or existing project. The harness keeps each user's sessions, memory, and artifacts in `.ai-harness/` and connects your AI client's project instructions and hooks. Your project's README and Git index stay untouched.

## Install

Run from the project root on macOS or Linux with Python 3.9+, `curl`, and `tar`:

```sh
installer=$(curl -fsSL https://raw.githubusercontent.com/Ryllaz/ai-project-scaffold/main/install.sh) && sh -c "$installer"
```

On Windows, open PowerShell 5.1 or later in the project root with Python 3.9+ available as `python`:

```powershell
& ([scriptblock]::Create((Invoke-RestMethod -UseBasicParsing https://raw.githubusercontent.com/Ryllaz/ai-project-scaffold/main/install.ps1)))
```

Enter the assistant's role and specialty. Open the project in your AI client, review any hook prompts, and start a chat. For a managed chat with Codex CLI, run the following command (use `python` on Windows):

```sh
python3 .ai-harness/harness.py chat --title "Project planning" -- codex exec --skip-git-repo-check --sandbox workspace-write -
```

## Update

On macOS or Linux, run between agent turns. To preview changes first, append `-- --check` to this command:

```sh
updater=$(curl -fsSL https://raw.githubusercontent.com/Ryllaz/ai-project-scaffold/main/update.sh) && sh -c "$updater"
```

Updates preserve the role, local settings, and user data. Conflicting edits stop the update. Before applying changes, the updater prints the path to its recovery ZIP.

## Repository layout

```text
.
├── install.sh / install.ps1  # Install on Unix or Windows
├── update.sh                # Update on macOS or Linux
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
