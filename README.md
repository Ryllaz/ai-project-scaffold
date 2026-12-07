# AI Project Scaffold

Create a local workspace for an assistant or a team of agents using Python 3.9+ and its standard library.

## Install in an empty project folder

Open a terminal in the folder you want to use. On macOS or Linux with `curl`, `tar`, and Python 3.9+ installed, run

```sh
installer=$(curl -fsSL https://raw.githubusercontent.com/Ryllaz/ai-project-scaffold/main/install.sh) && sh -c "$installer"
```

Enter your assistant's role and specialty at the prompt. The installer downloads the shared files from `main` as a GitHub archive, including hidden project settings. Your folder can already contain its own `.git` directory or worktree pointer. Installation preserves it and leaves the choice of what to stage and commit to you. Any other existing entry stops installation before the archive download. If you interrupt the role prompt, resume with `python3 init.py`.

## Set up a local copy

If you already have the scaffold files, run

```sh
python3 init.py
```

Enter the assistant's role and specialty when prompted. The harness remembers the local user name and asks for it once if needed. To create an independent workspace, run `python3 init.py ./my-assistant`. For unattended setup, add `--role-file role.md --user "Alex"`.

In-place setup updates the role section of `AGENTS.md`, the local profile, and the project hooks. A new workspace gets its own programs, rules, hook configuration, and guide. Edit [AGENTS.md](./AGENTS.md) for all shared agent instructions. `CLAUDE.md` and `GEMINI.md` are separate Markdown files that direct each client to read it. Use the same relative Markdown link in any new client entry file, adjusting the path if that file is in a subdirectory. Assistants communicate in the user's language.

## Local preferences

Edit `config.yml` in the workspace root. Setup creates it from [config.example.yml](config.example.yml) on first use and preserves your edits on later runs. Each new workspace starts from the example. Git ignores the local copy.

```yaml
language: uk
subagents:
  model: inherit
  reasoning_effort: high
```

Use `auto` for the user's language or choose a preferred reply language. Set `model` to an identifier supported by your client's subagent launcher. Set `reasoning_effort` to a level that launcher supports. The default for both is `inherit`. These settings apply when the assistant delegates work. The primary model still comes from your client or runner command.

Managed chat and prompt hooks that support additional context send the YAML to the assistant on each turn. Other workspace agents read it through the shared rules. Keep credentials in your runner's environment. For a web chat without workspace access, supply the preferences you want that chat to use.

## Record a conversation

### Managed chat

With Codex CLI installed and signed in, run

```sh
python3 harness.py chat --title "Course outline" -- codex exec --skip-git-repo-check --sandbox workspace-write -
```

Each input line starts a turn. The harness writes the user message before launching the model. It appends each decoded chunk of the reply to the session Markdown file, flushes it, and calls `fsync` before displaying the text. If the process stops, the journal retains the chunks already saved. A journal write error stops the managed turn. Concurrent harness writers lock the journal during each write.

The command after `--` can be any trusted program that accepts a UTF-8 prompt on stdin and writes its visible reply to stdout. It receives the role, the current message, up to 4000 characters from the end of this session, and a directory named in `HARNESS_OUTBOX`. After each turn the harness archives output files and links them from the journal. If archiving is interrupted, check `users/…/outbox/` for remaining files.

The session ID is printed at startup. On macOS and Linux, press Ctrl-D to finish. To resume, replace `--title "Course outline"` with `--session ID`. Add `--recall "keyword"` before `--` to include up to 1500 characters of matches from the same user's other sessions.

### Native clients

Open the **workspace root** in the client. Enable or trust the project hooks when the client prompts, then start a new chat. The hooks run a local Python command on each delivered event. They associate the client's conversation ID with one Markdown file. A replay with the same event ID and text is recorded once.

| Client | Recording mechanism |
| --- | --- |
| Codex | Project hooks in `.codex/hooks.json` handle prompt submission and the completed reply. [Codex hooks](https://developers.openai.com/codex/hooks) |
| Claude Code | Project hooks in `.claude/settings.json` handle prompt submission and the completed reply. [Claude Code hooks](https://code.claude.com/docs/en/hooks) |
| Gemini CLI | Project hooks in `.gemini/settings.json` handle the before-agent and after-agent events. [Gemini CLI hooks](https://geminicli.com/docs/hooks/reference/) |
| Cursor | Project hooks in `.cursor/hooks.json` handle prompt submission and each completed assistant message. [Cursor hooks](https://cursor.com/docs/agent/hooks) |
| Antigravity or a client with hooks disabled | The agent follows the recording procedure in `AGENTS.md`. Use managed chat with a compatible runner when recording must be enforced by the harness. [Antigravity workspace rules](https://antigravity.google/docs/rules/) |
| ChatGPT, Claude, or Gemini in a browser | Supply `AGENTS.md` as project instructions or paste it into the conversation. Provide relevant excerpts and attachments when resuming. [ChatGPT projects](https://help.openai.com/en/articles/10169521-projects-in-chatgpt) |

Native recording depends on the client delivering its events. A crash before the completion event can leave only the prompt. For a browser chat without a workspace connection, save a UTF-8 Markdown transcript, download its attachments, and import them together

```sh
python3 harness.py import ~/Downloads/chat.md ~/Downloads/report.pdf
```

Each import creates one session and prints its ID. Add later attachments with `artifact ID path`.

## Long-term memory

Ask naturally in your own language, for example “Remember that my reports use metric units.” The agent saves an explicit request and can also select confirmed preferences and project decisions that are useful beyond the current turn. An explicit `Remember: …` or `/remember …` message is saved directly when the harness receives the user message. Native hooks and managed chat also recognize the Ukrainian “Запам’ятай: …” form.

Each note is a UTF-8 Markdown file in `users/<user>/memory/YYYY-MM-DD/`. It contains the full note, its origin (`requested` or `inferred`), and a relative link to the source session. A named topic can be corrected by saving under the same title. Repeated saves of an identical fact without a title reuse its file.

```sh
python3 harness.py remember ID --title "Report units" < units.md
python3 harness.py remember ID --title "Release cadence" --inferred < decision.md
python3 harness.py recall --query "report units" --budget 1200
```

On each new prompt, managed chat and hooks that can supply context include up to 1200 characters of matching memories from the same user. Search uses whole words and ranks by the number of shared terms. Other workspace agents run `recall` themselves. It returns excerpts and paths relative to the user's archive. To inspect recent notes across topics, run it without a query.

A managed text-only runner can send its selected memories through the optional first-line `HARNESS_MEMORY` protocol in [the shared instructions](AGENTS.md). For a web chat without local access, import the transcript first, then use its printed ID and `remember` to save the accompanying Markdown notes.

## Archive layout

```text
.harness/
  profiles/
users/
  <name>-<identifier>/
    sessions/
    memory/
    artifacts/
    outbox/
```

The scaffold's `users/_template/` shows the four directories prepared for each user. Date directories appear on the first corresponding write. A session stays under its start date. Each artifact is filed under the date it was archived. Archive dates and filenames use UTC. Relative links let you move the workspace as a unit.

Profiles, journals, and text artifacts use UTF-8 Markdown. Notes retain their text. Code, CSV, JSON, and other structured formats use code blocks. Binary attachments such as images and PDFs retain their format. UTF-8 and UTF-16/32 with a byte-order mark are detected automatically. For another encoding, use `python3 harness.py artifact ID notes.txt --encoding cp1251`.

User selection follows this order: `--user`, `HARNESS_USER`, the saved local profile, the operating system login, then a one-time prompt. Use `python3 harness.py --user "Alex" context` for one command or `python3 harness.py identify "Alex"` to update the saved name. A short hash distinguishes names that look alike after filename cleanup. Filesystem permissions control access.

### Several users in one workspace

Sessions and memories share the same owner directory. Within that directory, memories persist across conversations. Two people may use the same topic title and update their notes independently.

For a shared OS login or service, set `HARNESS_MULTI_USER=1` in its environment. Supply a stable, distinct owner for each client process, including its hooks and subagents. A service should take this value from the authenticated caller. For example, start these clients in separate terminals:

```sh
HARNESS_MULTI_USER=1 HARNESS_USER=alice codex
HARNESS_MULTI_USER=1 HARNESS_USER=bob codex
```

In this mode, a missing owner stops the operation before memory is read or written. For an individual CLI call, `--user` selects the owner. Inside a conversation, use `python3 harness.py --user alice recall --session ID --query "calendar"` to verify ownership before searching Alice's memories across sessions. The `identify` command changes the single-user default for an OS login. File permissions and the host application's access controls govern direct access to the underlying archive.

## Retrieve context

```sh
python3 harness.py context
python3 harness.py context --query "lecture"
python3 harness.py context --session ID --budget 1500
```

The first command lists up to ten recent sessions. The second searches titles and text, newest first. The third reads the end of one session within a character budget. Open linked artifacts as needed.

## Integrate another agent

```sh
sid=$(python3 harness.py start "Lecture preparation")
python3 harness.py append "$sid" user < question.md
python3 harness.py append "$sid" assistant < answer.md
python3 harness.py artifact "$sid" slides.pdf
```

Send each message to `append` on stdin as it arrives. It accepts multiline Markdown. Wait for success before processing the request or delivering the response. Pass the same session ID and user name to collaborators in one conversation. Give separate conversations their own IDs.
