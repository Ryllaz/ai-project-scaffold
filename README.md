# AI Project Scaffold

Install a provider-neutral assistant workspace in a new or existing project. The installer adds one directory, `.ai-harness/`. The host project keeps its README, instructions, client settings and Git index. Git is optional.

## Install

From the project directory on macOS or Linux, run the following command with `curl`, `tar`, and Python 3.9+ available.

```sh
installer=$(curl -fsSL https://raw.githubusercontent.com/Ryllaz/ai-project-scaffold/main/install.sh) && sh -c "$installer"
```

Enter the assistant's role and specialty at the prompt. Setup remembers the local user name and asks for it if needed. An existing `.ai-harness` path is reserved for its owner. To change the role of an installed harness, run `python3 .ai-harness/init.py`.

## Use the harness

From your project root, start a session or launch a managed chat with a runner such as Codex CLI.

```sh
python3 .ai-harness/harness.py start "Project planning"
python3 .ai-harness/harness.py chat --title "Project planning" -- codex exec --skip-git-repo-check --sandbox workspace-write -
```

The managed runner works in the project root. For native project hooks, open `.ai-harness/` as the client workspace and enable its hooks. If your client is open at the host project root, you can explicitly reference `.ai-harness/AGENTS.md`. The [workspace guide](.ai-harness/GUIDE.md) covers native clients, recording, memory, artifacts, and context retrieval.

## Template layout

| Path | Purpose |
| --- | --- |
| `install.sh` | Download the shared template as a GitHub archive. |
| `init.py`, `harness.py` | Run setup or the harness directly from this template checkout. |
| `.ai-harness/AGENTS.md` | Shared instructions and the assistant's role. |
| `.ai-harness/config.example.yml` | Defaults used to create the local `config.yml`. |
| `.ai-harness/users/` | Separate Markdown sessions, memories and artifacts for each user. |
| `.ai-harness/.harness/profiles/` | Local user identities. |

From a local template checkout, run `python3 init.py /path/to/project` to install in another directory or `python3 init.py` to personalize this checkout. Run the test suite with `python3 -B -m unittest discover -s .ai-harness/tests`.

### Existing flat-layout workspaces

For an older standalone installation, back up the workspace before migrating. Install the harness in the project, then copy your old user directories into `.ai-harness/users/`, your profiles into `.ai-harness/.harness/profiles/`, and your local preferences into `.ai-harness/config.yml`. Preserve any custom role and instructions in `.ai-harness/AGENTS.md`. Check a known session with `python3 .ai-harness/harness.py context --session ID` before retiring the old files. The installer only creates its own directory.
