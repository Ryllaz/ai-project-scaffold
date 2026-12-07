"""Personalize this assistant workspace or create a standalone copy."""
import argparse
from pathlib import Path
import shutil
import sys
import tempfile

sys.dont_write_bytecode = True
from harness import username
from connect import connected, with_import_index
from hooks import CLIENTS
from update import PROGRAMS, RECEIPT, receipt, snapshot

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
    parser.add_argument("destination", nargs="?", type=Path, default=SOURCE.parent,
                        help="project directory that will contain .ai-harness")
    parser.add_argument("--role-file", type=Path, help="a UTF-8 file containing the system prompt")
    parser.add_argument("--user", help="name for the local user profile")
    args = parser.parse_args()
    project = args.destination.resolve()
    target = project / ".ai-harness"
    if target.is_symlink() or (target != SOURCE and target.exists()):
        parser.error(f"Installation path already exists: {target}. For an installed scaffold, run its .ai-harness/init.py.")
    role = (args.role_file.read_text(encoding="utf-8") if args.role_file else
            input("Describe the assistant's role and specialty: ")).strip()
    if not role or START in role or END in role:
        parser.error("Enter a role description without the reserved role markers.")
    rules = (SOURCE / "AGENTS.md").read_text(encoding="utf-8")
    prefix, start, rest = rules.partition(START)
    _, end, suffix = rest.partition(END)
    if not start or not end:
        parser.error("The role markers are missing from AGENTS.md.")
    rules = with_import_index(f"{prefix}{start}\n{role}\n{end}{suffix}")
    target.parent.mkdir(parents=True, exist_ok=True)
    # Stage only within the destination filesystem, including in-place updates.
    with tempfile.TemporaryDirectory(dir=target if target == SOURCE else target.parent) as staging:
        draft = Path(staging) / "assistant"
        draft.mkdir()
        staged_rules = draft / "AGENTS.md"
        staged_rules.write_text(rules, encoding="utf-8")
        if target == SOURCE:
            install_agent_pointers(target, Path(staging))
            with connected(project):
                create_local_config(target)
                username(target, args.user, remember=True)
                staged_rules.replace(target / "AGENTS.md")
        else:
            for name in PROGRAMS:
                shutil.copyfile(SOURCE / name, draft / name)
            for name in ("CLAUDE.md", "GEMINI.md"):
                pointer = SOURCE / name
                if pointer.is_file() and not pointer.is_symlink():
                    shutil.copyfile(pointer, draft / name)
            install_agent_pointers(draft, Path(staging))
            for folder in ("sessions", "artifacts", "outbox", "memory"):
                placeholder = draft / "users" / "_template" / folder / ".gitkeep"
                placeholder.parent.mkdir(parents=True)
                placeholder.touch()
            profiles = draft / ".harness" / "profiles"
            profiles.mkdir(parents=True)
            (profiles / ".gitkeep").touch()
            create_local_config(draft)
            (draft / "templates").mkdir()
            for client in CLIENTS:
                name = Path("templates") / f"{client}.json"
                shutil.copyfile(SOURCE / name, draft / name)
            # A standalone copy inherits the upstream baseline even when its parent was customized.
            prior = SOURCE / RECEIPT
            (draft / RECEIPT).write_bytes(prior.read_bytes() if prior.is_file() else receipt(snapshot()))
            username(draft, args.user, remember=True)
            with connected(project, draft):
                draft.rename(target)
    return target


if __name__ == "__main__":
    try:
        print(f"Assistant ready: {main()}")
    except (EOFError, OSError, ValueError) as exc:
        sys.exit(f"Setup interrupted: {exc}")
