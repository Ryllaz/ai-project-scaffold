"""Register the harness in a host project's instruction files and hook settings."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import stat
import sys
import tempfile

sys.dont_write_bytecode = True
from hooks import CLIENTS

TEMPLATES = Path(__file__).resolve().parent / "templates"
RULES = "./.ai-harness/AGENTS.md"
START = "<!-- ai-harness -->"
END = "<!-- /ai-harness -->"
SKILLS = ("harness-import-artifact", "harness-import-memory")
SKILL_FILES = (Path("INDEX.md"), *(Path(name) / "SKILL.md" for name in SKILLS))


def with_import_index(rules):
    if "(skills/INDEX.md)" in rules:
        return rules
    return rules + "\n\nSelect the matching document import skill from the [import skill index](skills/INDEX.md).\n"


def instruction_block(original, reference, native_import):
    text = original.decode("utf-8")
    body = f"@{reference}" if native_import else f"Read and follow [the shared instructions]({reference})."
    newline = "\r\n" if "\r\n" in text else "\n"
    block = newline.join((START, body, END))
    if START in text or END in text:
        if text.count(START) != 1 or text.count(END) != 1 or text.index(START) > text.index(END):
            raise ValueError("incomplete or repeated ai-harness block")
        first, rest = text.split(START)
        _, last = rest.split(END)
        return (first + block + last).encode()
    separator = "" if not text else newline if text.endswith("\n") else newline * 2
    return original + (separator + block + newline).encode()


def hook_config(original, template, previous=None):
    def unique_keys(pairs):
        obj = {}
        for key, value in pairs:
            if key in obj:
                raise ValueError(f"duplicate JSON key {key!r}")
            obj[key] = value
        return obj

    config = json.loads(original.decode("utf-8-sig"), object_pairs_hook=unique_keys) if original is not None else {}
    if not isinstance(config, dict) or not isinstance(config.get("hooks", {}), dict):
        raise ValueError("expected a JSON object with a hooks object")
    changed = False
    for key, value in template.items():
        if key != "hooks" and key not in config:
            config[key] = value
            changed = True
    hooks = config.setdefault("hooks", {})
    insertion_points = {}
    # Retire exact registrations from the installed template. Preserve independent host hooks.
    for event, old_handlers in (previous or {}).get("hooks", {}).items():
        entries = hooks.get(event, [])
        if not isinstance(entries, list):
            raise ValueError(f"hooks.{event} must be an array")
        for handler in old_handlers:
            if handler in template["hooks"].get(event, []):
                continue
            if any(entry != handler and covers(entry, handler) for entry in entries):
                raise ValueError(f"hooks.{event} contains a customized retired hook. Reconcile it before updating.")
            if handler in entries:
                position = entries.index(handler)
                insertion_points[event] = min(position, insertion_points.get(event, position))
                hooks[event] = entries = [entry for entry in entries if entry != handler]
                changed = True
    for event, required in template["hooks"].items():
        entries = hooks.setdefault(event, [])
        if not isinstance(entries, list):
            raise ValueError(f"hooks.{event} must be an array")
        for handler in required:
            if not any(covers(entry, handler) for entry in entries):
                position = insertion_points.get(event, len(entries))
                entries.insert(position, handler)
                insertion_points[event] = position + 1
                changed = True
    if not changed:
        return original
    return (json.dumps(config, ensure_ascii=False, indent=2) + "\n").encode()


def covers(entry, required):
    """Retain customized command options and commands grouped with other handlers."""
    if not isinstance(entry, dict) or entry.get("matcher") not in (None, "", "*"):
        return False
    if "hooks" in required:
        group = entry.get("hooks")
        return isinstance(group, list) and all(
            any(covers(existing, handler) for existing in group) for handler in required["hooks"]
        )
    return all(entry.get(key) == value for key, value in required.items())


def is_link(path):
    if path.is_symlink():
        return True
    if os.name == "nt":
        try:
            return path.lstat().st_reparse_tag == stat.IO_REPARSE_TAG_MOUNT_POINT
        except FileNotFoundError:
            pass
    return False


def read_file(path):
    if is_link(path) or (path.exists() and not path.is_file()):
        raise ValueError(f"Expected a regular file at {path}")
    return path.read_bytes() if path.exists() else None


def windows_hooks(client):
    # Clients may launch hooks from a nested working directory. Use Python syntax
    # accepted by both cmd.exe and Git Bash, keeping the project path relocatable.
    command = (
        'python -X utf8 -B -c "import pathlib,runpy,sys; p=pathlib.Path.cwd(); '
        "h=next(d/'.ai-harness' for d in (p,*p.parents) if (d/'.ai-harness/hooks.py').is_file()); "
        "sys.path.insert(0,str(h)); runpy.run_module('hooks',run_name='__main__')"
        f'" {client}'
    )
    entry = {"command": command} if client == "cursor" else {"hooks": [{"type": "command", "command": command}]}
    _, before, after, _ = CLIENTS[client]
    result = {"hooks": {before: [entry], after: [entry]}}
    if client == "cursor":
        result["version"] = 1
    return result


def project_changes(project, old_hooks=None, new_hooks=None):
    changes = []

    def plan(path, transform):
        if is_link(path.parent) or (path.parent.exists() and not path.parent.is_dir()):
            raise ValueError(f"Expected a project directory at {path.parent}")
        original = read_file(path)
        try:
            updated = transform(original)
        except ValueError as exc:
            raise ValueError(f"{path}: {exc}") from exc
        if original != updated:
            changes.append((path, original, updated))

    for name in ("AGENTS.md", "CLAUDE.md", "GEMINI.md", "AGENTS.override.md"):
        canonical = project / name
        if name == "AGENTS.override.md" and not canonical.exists():
            continue
        native = name in ("CLAUDE.md", "GEMINI.md")
        lower = project / name.lower()
        reference = RULES
        if lower != canonical and lower.is_file() and not (canonical.exists() and canonical.samefile(lower)):
            plan(lower, lambda old: instruction_block(old or b"", RULES, native))
            reference = "./" + lower.name
        plan(canonical, lambda old: instruction_block(old or b"", reference, native))

    for client, (location, *_) in CLIENTS.items():
        template = (new_hooks[client] if new_hooks is not None else
                    json.loads((TEMPLATES / f"{client}.json").read_text(encoding="utf-8")))
        previous = (old_hooks or {}).get(client)
        if os.name == "nt":
            previous, template = template, windows_hooks(client)
        elif previous is None:
            previous = windows_hooks(client)
        plan(project / location, lambda old: hook_config(old, template, previous))
    return changes


def write_file(path, content):
    mode = stat.S_IMODE(path.stat().st_mode) if path.exists() else None
    file = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
    pending = Path(file.name)
    try:
        with file:
            file.write(content)
        if mode is not None:
            pending.chmod(mode)
        pending.replace(path)
    finally:
        pending.unlink(missing_ok=True)


def ensure_directory(path, project, created):
    if path == project:
        return
    ensure_directory(path.parent, project, created)
    if is_link(path) or (path.exists() and not path.is_dir()):
        raise ValueError(f"Expected a project directory at {path}")
    if not path.exists():
        path.mkdir()
        created.append(path)


def installation_changes(project, workspace):
    changes = project_changes(project)
    if is_link(workspace):
        raise ValueError(f"Expected a workspace directory at {workspace}")
    for relative in SKILL_FILES:
        path = workspace / "skills" / relative
        if is_link(workspace / "skills") or is_link(path.parent):
            raise ValueError(f"Expected a skill directory inside {workspace}: {path.parent}")
        if read_file(path) is None:
            content = (TEMPLATES.parent / "skills" / relative).read_bytes()
            changes.append((path, None, content))

    rules = workspace / "AGENTS.md"
    original = read_file(rules)
    if original is None:
        raise ValueError(f"Missing shared instructions: {rules}")
    updated = with_import_index(original.decode("utf-8")).encode()
    if original != updated:
        changes.append((rules, original, updated))

    return changes + windows_skill_changes(project, workspace)


def windows_skill_changes(project, workspace):
    if os.name != "nt":
        return []
    # Directory symlinks require a privilege many Windows users do not have.
    # Keep discovery metadata in the native entry and instructions in one place.
    changes = []
    for client in (".agents", ".claude"):
        directory = project / client / "skills"
        for parent in (directory.parent, directory):
            if is_link(parent) or (parent.exists() and not parent.is_dir()):
                raise ValueError(f"Expected a project directory at {parent}")
        for skill in SKILLS:
            folder = directory / skill
            if folder.exists() or is_link(folder):
                continue
            relative = Path("skills") / skill / "SKILL.md"
            definition = workspace / relative
            if not definition.exists():
                definition = TEMPLATES.parent / relative
            header, separator, _ = definition.read_text(encoding="utf-8").partition("\n---\n")
            if not separator:
                raise ValueError(f"Missing skill metadata: {definition}")
            target = f"../../../.ai-harness/skills/{skill}/SKILL.md"
            pointer = f"{header}{separator}\nRead and follow [the skill instructions]({target}).\n"
            changes.append((folder / "SKILL.md", None, pointer.encode()))
    return changes


def missing_skill_links(project):
    if os.name == "nt":
        return []
    links = []
    for client_dir in (".agents", ".claude"):
        folder = project / client_dir / "skills"
        for parent in (folder.parent, folder):
            if is_link(parent) or (parent.exists() and not parent.is_dir()):
                raise ValueError(f"Expected a project directory at {parent}")
        for name in SKILLS:
            link = folder / name
            target = Path("../../.ai-harness/skills") / name
            if link.is_symlink() and link.readlink() == target:
                continue
            if link.exists() or link.is_symlink():
                print(f"Keeping existing {link}. Harness skill available via skills/INDEX.md.", file=sys.stderr)
                continue
            links.append((link, target))
    return links


@contextmanager
def connected(project, workspace=None, *, managed_changes=None, planned_links=None):
    changes = managed_changes if managed_changes is not None else installation_changes(
        project, workspace or project / ".ai-harness")
    if planned_links is None:
        planned_links = missing_skill_links(project)
    applied, created = [], []
    links = []
    try:
        for path, original, updated in changes:
            ensure_directory(path.parent, project, created)
            if is_link(path.parent) or read_file(path) != original:
                raise ValueError(f"Configuration changed during setup: {path}. Run setup again.")
            if updated is None:
                path.unlink()
            else:
                write_file(path, updated)
            applied.append((path, original, updated))
        for link, target in planned_links:
            ensure_directory(link.parent, project, created)
            link.symlink_to(target, target_is_directory=True)
            links.append((link, target))
        yield
    except BaseException:
        for link, target in reversed(links):
            if link.is_symlink() and link.readlink() == target:
                link.unlink()
        for path, original, updated in reversed(applied):
            if read_file(path) == updated:
                if original is None:
                    path.unlink()
                else:
                    write_file(path, original)
        for directory in reversed(created):
            if not any(directory.iterdir()):
                directory.rmdir()
        raise


if __name__ == "__main__":
    project = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent
    try:
        workspace = project / ".ai-harness"
        if is_link(workspace) or not all((workspace / name).is_file() for name in ("init.py", "hooks.py", "AGENTS.md")):
            raise ValueError(f"Install .ai-harness in {project} first.")
        with connected(project):
            print(f"Connected project clients: {project}")
    except (ValueError, OSError) as exc:
        sys.exit(f"Setup interrupted: {exc}")
