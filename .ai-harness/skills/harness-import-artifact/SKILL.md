---
name: harness-import-artifact
description: Archive a file or attachment for the current user and link it to the active session. Choose this for “add this document”, “keep this PDF”, or “save this output” when the user wants the file itself.
---

# Import an artifact

From the project root, use the current conversation's archive owner and session ID. Resolve the attachment to a readable local file. For pasted content explicitly requested as a file, save it temporarily with a descriptive basename and the appropriate extension.

```sh
python3 .ai-harness/harness.py --user "$owner" artifact "$sid" "$source"
```

Run once per file. The harness preserves binary formats, renders text as Markdown, assigns the UTC date and timestamped filename, and links the result from the journal. Use `--encoding` for a known legacy text encoding. Leave the source intact.

Return the path printed on success for each file. If a batch stops, report which files succeeded so a retry can start with the first unfinished file.
