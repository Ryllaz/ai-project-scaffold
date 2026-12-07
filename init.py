"""Personalize this assistant workspace or create a standalone copy."""
import argparse
from pathlib import Path
import shutil
import sys
import tempfile

sys.dont_write_bytecode = True
from harness import username
from hooks import CLIENTS, install

SOURCE = Path(__file__).resolve().parent
START, END = "<!-- role -->", "<!-- /role -->"


def install_agent_pointers(root, staging):
    for name in ("CLAUDE.md", "GEMINI.md"):
        destination = root / name
        if destination.is_file() and not destination.is_symlink():
            if destination.read_text(encoding="utf-8").strip() not in ("AGENTS.md", "@AGENTS.md"):
                continue  # Preserve existing client-specific Markdown.
        pointer = staging / name
        pointer.write_text("Read and follow [AGENTS.md](./AGENTS.md) for all shared project instructions.\n",
                           encoding="utf-8")
        # Replace the directory entry itself, including a legacy symlink.
        pointer.replace(destination)


def create_local_config(root):
    template = (root / "config.example.yml").read_bytes()
    try:
        local = (root / "config.yml").open("xb")
    except FileExistsError:
        return
    with local:
        local.write(template)


def main():
    parser = argparse.ArgumentParser(description="Set the role here or create a separate assistant")
    parser.add_argument("destination", nargs="?", type=Path, default=SOURCE,
                        help="this scaffold directory or a new directory for a standalone assistant")
    parser.add_argument("--role-file", type=Path, help="a UTF-8 file containing the system prompt")
    parser.add_argument("--user", help="name for the local user profile")
    args = parser.parse_args()
    target = args.destination.resolve()
    if target != SOURCE and (target.exists() or args.destination.is_symlink()):
        parser.error(f"Choose a new directory. Path already exists: {target}")
    role = (args.role_file.read_text(encoding="utf-8") if args.role_file else
            input("Describe the assistant's role and specialty: ")).strip()
    if not role or START in role or END in role:
        parser.error("Enter a role description without the reserved role markers.")
    rules = (SOURCE / "AGENTS.md").read_text(encoding="utf-8")
    prefix, start, rest = rules.partition(START)
    _, end, suffix = rest.partition(END)
    if not start or not end:
        parser.error("The role markers are missing from AGENTS.md.")
    rules = f"{prefix}{start}\n{role}\n{end}{suffix}"
    target.parent.mkdir(parents=True, exist_ok=True)
    # Stage only within the destination filesystem, including in-place updates.
    with tempfile.TemporaryDirectory(dir=target if target == SOURCE else target.parent) as staging:
        draft = Path(staging) / "assistant"
        draft.mkdir()
        staged_rules = draft / "AGENTS.md"
        staged_rules.write_text(rules, encoding="utf-8")
        install_agent_pointers(target if target == SOURCE else draft, Path(staging))
        if target == SOURCE:
            create_local_config(target)
            for client in CLIENTS:
                install(target, client)
            username(target, args.user, remember=True)
            staged_rules.replace(target / "AGENTS.md")
        else:
            for name in ("init.py", "harness.py", "hooks.py", "README.md", ".gitignore", "config.example.yml"):
                shutil.copyfile(SOURCE / name, draft / name)
            create_local_config(draft)
            for client in CLIENTS:
                install(draft, client)
            username(draft, args.user, remember=True)
            draft.rename(target)
    print(f"Assistant ready: {target}")


if __name__ == "__main__":
    try:
        main()
    except (EOFError, OSError, ValueError) as exc:
        sys.exit(f"Setup interrupted: {exc}")
