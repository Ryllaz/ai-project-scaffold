# Choose an import skill

Choose by the requested destination, regardless of the document format or the user's language.

| What the user wants | Skill |
| --- | --- |
| Keep a file or attachment, including a plain “add this document” | [Import an artifact](harness-import-artifact/SKILL.md) |
| Recall document text, a preference, or a decision in future sessions | [Import memory](harness-import-memory/SKILL.md) |

Follow the matching skill. If the user specifies two destinations, perform both and report each result. For “add this” with neither an identifiable source nor a clear intent, ask one question about the missing detail.

Use the archive owner and session ID established by the shared instructions. The examples use shell variables for these values and for local paths. Pass document text on stdin as data. Use the harness to generate archive paths and names.
