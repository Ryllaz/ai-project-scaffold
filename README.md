# AI Project Scaffold

Install a provider-neutral assistant workspace in a new or existing project. The installer keeps the role, code, preferences, and user data in `.ai-harness/` and connects the project's native AI clients to it. The host project keeps its README and Git index. Git is optional.

## Install

From the project directory on macOS or Linux, run the following command with `curl`, `tar`, and Python 3.9+ available.

```sh
installer=$(curl -fsSL https://raw.githubusercontent.com/Ryllaz/ai-project-scaffold/main/install.sh) && sh -c "$installer"
```

Enter the assistant's role and specialty at the prompt. Setup remembers the local user name and asks for it if needed. Run the same install command in a project with an earlier `.ai-harness/` installation to connect its clients and keep the current role, preferences and journals. To change the role of an installed harness, run `python3 .ai-harness/init.py`.

## Update an installed project

From the host project root, run this command to apply the latest template from `main`. Git and an empty working tree are optional.

```sh
updater=$(curl -fsSL https://raw.githubusercontent.com/Ryllaz/ai-project-scaffold/main/update.sh) && sh -c "$updater"
```

To preview the same update without writing to the project, pass `--check`:

```sh
updater=$(curl -fsSL https://raw.githubusercontent.com/Ryllaz/ai-project-scaffold/main/update.sh) && sh -c "$updater" -- --check
```

The updater refreshes the shared runtime, instructions, skills, template defaults and client registrations. It preserves the role between the markers in `.ai-harness/AGENTS.md`. User archives, profiles, local `config.yml`, project code, README and Git metadata stay in place. Existing client settings are merged by event. Run the update between agent turns and review changed hooks when your client prompts.

The updater compares each managed file with its upstream fingerprint in `.ai-harness/template-state.md`. On the first update of an older installation it recognizes the previously published template files. Local edits are kept when the upstream file is unchanged. An overlapping edit or an unrecognized older version stops the update and names the file to reconcile before retrying. Files outside the current template inventory are retained.

Before applying changes, the updater prints the path of a private recovery ZIP under `.ai-harness/.harness/updates/YYYY-MM-DD/`. It automatically rolls back applied writes on a handled failure. To reverse a successful update, extract the ZIP into a separate directory, restore the files from `before/` to their matching project paths, and review `added-paths.md` for new files and links to remove. Preserve any edits made since the update. A repeat run on an up-to-date installation creates no backup.

## Use the harness

From your project root, start a session or launch a managed chat with a runner such as Codex CLI.

```sh
python3 .ai-harness/harness.py start "Project planning"
python3 .ai-harness/harness.py chat --title "Project planning" -- codex exec --skip-git-repo-check --sandbox workspace-write -
```

The managed runner works in the project root. For native clients, open the project root, review the new hooks when prompted, and start a new chat. The [workspace guide](.ai-harness/GUIDE.md) covers native clients, recording, memory, artifacts, and context retrieval.

## How clients connect

When a user asks to add a document, the agent can choose from two [import skills](.ai-harness/skills/INDEX.md). “Keep this PDF” archives a file, and “remember the reporting units” saves a user-scoped memory. The installer exposes the skills through relative directory links in `.agents/skills/` and `.claude/skills/`. Clients that read the shared instructions can also use the Markdown index.

Setup appends a marked block to each root instruction file, creating the file when needed. Existing project instructions stay in place. All three blocks refer to the same role and rules in `.ai-harness/AGENTS.md`.

| Client | Instructions at the project root | Hook registration |
| --- | --- | --- |
| Codex | Markdown link in `AGENTS.md` and an existing `AGENTS.override.md` | `.codex/hooks.json` |
| Claude Code | Relative file import in `CLAUDE.md` | `.claude/settings.json` |
| Gemini CLI | Relative file import in `GEMINI.md` | `.gemini/settings.json` |
| Cursor | Shared `AGENTS.md` | `.cursor/hooks.json` |
| Antigravity | Workspace instructions in `AGENTS.md` or `GEMINI.md` | Recording procedure in the shared instructions |

Setup reads the JSON registrations in `.ai-harness/templates/` and merges missing commands into each client's event lists. Existing settings and hook order are preserved. Each registered command runs the same project-local `.ai-harness/hooks.py`. On new installations, run `python3 .ai-harness/connect.py` to repair the connections without changing the role. The installer validates all target files before applying the registrations and reports the path of an invalid JSON file, symbolic link or malformed instruction block. Existing JSON settings must be strict JSON.

## Template layout

| Path | Purpose |
| --- | --- |
| `install.sh` | Download the shared template as a GitHub archive. |
| `update.sh` | Preview or apply the latest template to an existing workspace. |
| `init.py`, `harness.py` | Run setup or the harness directly from this template checkout. |
| `.ai-harness/AGENTS.md` | Shared instructions and the assistant's role. |
| `.ai-harness/config.example.yml` | Defaults used to create the local `config.yml`. |
| `.ai-harness/users/` | Separate Markdown sessions, memories and artifacts for each user. |
| `.ai-harness/.harness/profiles/` | Local user identities. |

From a local template checkout, run `python3 init.py /path/to/project` to install in another directory or `python3 init.py` to personalize this checkout. Run the test suite with `python3 -B -m unittest discover -s .ai-harness/tests`.

### Existing flat-layout workspaces

For an older standalone installation, back up the workspace before migrating. Install the harness in the project, then copy your old user directories into `.ai-harness/users/`, your profiles into `.ai-harness/.harness/profiles/`, and your local preferences into `.ai-harness/config.yml`. Preserve any custom role and instructions in `.ai-harness/AGENTS.md`. Check a known session with `python3 .ai-harness/harness.py context --session ID` before retiring the old files. Root instruction and hook files receive the client registrations described above.
