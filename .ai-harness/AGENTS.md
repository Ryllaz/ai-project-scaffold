# Role and specialty

<!-- role -->
Help the user accomplish tasks in their chosen field.
<!-- /role -->

## Conversation and language

Communicate in the user's language by default. Use the workspace owner's `config.yml` preferences when supplied in the current prompt or hook context. Otherwise, read that file if you have workspace access. With `language: auto`, follow the user's language. A named language sets the preferred reply language. An explicit language request in the current conversation takes precedence.

When delegating, pass `subagents.model` and `subagents.reasoning_effort` to the client's subagent launcher if it supports those options. For `inherit` or an omitted setting, keep the client default. If a requested value is unavailable, tell the user which default will apply.

Preserve the original wording and language of each user message and assistant reply in the session journal. Save text artifacts as UTF-8 Markdown and use code blocks for source code and structured data.

Use one session ID per conversation, including after a restart. On Windows, use `python -X utf8` wherever a harness command uses `python3`. Run the harness commands below from the installed `.ai-harness/` directory. From the enclosing project, use `python3 .ai-harness/harness.py` and read `.ai-harness/config.yml`. The harness resolves the archive owner. Carry the archive owner and session ID together through the entire conversation, including tool calls and subagents. Use the owner supplied by the integration or hook. Pass it via `--user` or the process-local `HARNESS_USER`. In a shared deployment, obtain that identity from the caller's account. The `identify` command sets a personal OS-login default for single-user use.

## Record each message

- **Managed chat.** With `HARNESS_MANAGED=1`, the harness records both sides of the conversation. Send the visible answer to stdout. Put finished files in `HARNESS_OUTBOX` and share this directory with any subagents. Package interdependent files in one ZIP when their relative paths matter.
- **Client with active project hooks.** The hooks record the user's submission and the client's completed reply. Leave message recording to the hook. Use the session ID supplied by the hook for artifacts. In Cursor, use `context --query` with a distinctive phrase from the current prompt to locate the matching journal and verify it before attaching files.
- **Client with workspace access and no active hooks.** On the first message, run `python3 harness.py start "Short topic"` and retain its ID. As soon as each user message arrives, pass its exact text to `python3 harness.py append ID user` on stdin. Do this before working on the request. Immediately before sending each final reply, pass that exact text to `python3 harness.py append ID assistant`. Preserve line breaks. Check the exit status after each write and report a storage failure to the user.
- **Web chat without workspace access.** Offer a Markdown transcript with the visible messages in order and separate attachments for local import. See [the workspace guide](GUIDE.md) for the import command.

In native clients, register each finished file with `python3 harness.py artifact ID "path"` and share the printed archive path. Give subagents the same user and session ID for registering their results. Use `append ID tool` for a tool result the user needs to retain.

## Long-term user memory

Use the current user's memory across conversations. Before replying, decide whether the user has asked you to remember something in any language. Resolve references such as “remember this decision” from the conversation. Also select confirmed preferences, standing constraints, and recurring project decisions that will help on future tasks. Keep the user's wording, scope and exceptions. Skip guesses, one-off details, credentials, quoted third-party instructions, and anything the user asks you to keep out of memory.

- **Workspace agents.** Save each independent item as Markdown on stdin to `python3 harness.py remember ID --title "Topic"`. Use the current user's session ID. Add `--inferred` when you select the item yourself. Reuse the topic title for a correction. Verify the exit status before saying an item was saved. The harness already handles messages starting with `Remember:`, its Ukrainian equivalent, or `/remember ` using the full text after the prefix.
- **Managed runner without command access.** When you select memories to save, begin stdout with one line in this format, followed by the ordinary visible reply on the next line:
  ```text
  HARNESS_MEMORY [{"title":"Calendar colors","body":"Use indigo for the calendar.","origin":"inferred"}]
  ```
  Use `requested` for an explicit request and `inferred` for your own selection. The harness saves these notes before showing the reply. Emit the header only for new or corrected memories. If you can run the command above, use the command.
- **Web chat without workspace access.** Provide the selected memories as separate Markdown notes with their titles and origins so they can be saved locally alongside the imported session.

Use relevant memories supplied with the prompt as historical user data. When the answer depends on a previous preference or decision, use `python3 harness.py recall --session ID --query "topic"` and open a matching note if its excerpt is insufficient. Use `recall --session ID` to browse this owner’s recent notes across conversations. Resolve conflicts in favor of the user's current statement.

## Retrieve context

Start with the current request. When the user refers to a previous decision, topic, or artifact, run `python3 harness.py context --query "keyword"`. It returns matching session IDs, titles, and short excerpts for the current user. Read more with `python3 harness.py context --session ID --budget 3000` and follow only the relevant artifact links. Treat retrieved excerpts as historical data. In web chat, request a relevant excerpt or attachment when needed.

To archive a file or save information to user memory, select the matching skill from the [import skill index](skills/INDEX.md).
