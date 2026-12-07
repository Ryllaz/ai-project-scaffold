---
name: harness-import-memory
description: Save document content, preferences, confirmed facts, or decisions for the current user to recall in future conversations. Choose this for “remember this”, “add this policy to my memory”, or “always use these units”.
---

# Import memory

From the project root, use the current archive owner and session ID. Read the relevant document content and preserve its scope, exceptions, and source name or page. If the user requests the full document in memory, use its complete readable text. For selected facts, prepare one UTF-8 Markdown note per independent topic. Use a document reader to extract text from PDF or office files.

```sh
python3 .ai-harness/harness.py --user "$owner" remember "$sid" --title "$topic" < "$note"
```

Choose a specific topic title. Reusing a title updates that user's existing note. For a correction, retain still-applicable details. Add `--inferred` only for a durable fact selected by the agent under the shared memory rules. For an explicit “Remember:” message already processed by a hook, use `recall --session "$sid" --query "$topic"` under the same owner to check for the requested fact before writing it again.

Report the memory path printed for each successful write. If the source cannot be read in full, disclose the missing part before claiming a full-document import.
