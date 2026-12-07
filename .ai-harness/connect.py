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


def read_file(path):
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise ValueError(f"Expected a regular file at {path}")
    return path.read_bytes() if path.exists() else None


def project_changes(project, old_hooks=None, new_hooks=None):
    changes = []

    def plan(path, transform):
        if path.parent.is_symlink() or (path.parent.exists() and not path.parent.is_dir()):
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
        plan(project / location, lambda old: hook_config(old, template, (old_hooks or {}).get(client)))
    return changes


def write_file(path, content):
    mode = stat.S_IMODE(path.stat().st_mode) if path.exists() else None
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as file:
        pending = Path(file.name)
        try:
            file.write(content)
            file.flush()
            if mode is not None:
                os.fchmod(file.fileno(), mode)
            pending.replace(path)
        finally:
            pending.unlink(missing_ok=True)


def ensure_directory(path, project, created):
    if path == project:
        return
    ensure_directory(path.parent, project, created)
    if path.is_symlink() or (path.exists() and not path.is_dir()):
        raise ValueError(f"Expected a project directory at {path}")
    if not path.exists():
        path.mkdir()
        created.append(path)


def installation_changes(project, workspace):
    changes = project_changes(project)
    if workspace.is_symlink():
        raise ValueError(f"Expected a workspace directory at {workspace}")
    for relative in SKILL_FILES:
        path = workspace / "skills" / relative
        if (workspace / "skills").is_symlink() or path.parent.is_symlink():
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

    return changes


def missing_skill_links(project):
    links = []
    for client_dir in (".agents", ".claude"):
        folder = project / client_dir / "skills"
        for parent in (folder.parent, folder):
            if parent.is_symlink() or (parent.exists() and not parent.is_dir()):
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
            if path.parent.is_symlink() or read_file(path) != original:
                raise ValueError(f"Configuration changed during setup: {path}. Run setup again.")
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
        if not (project / ".ai-harness/hooks.py").is_file() or not (project / ".ai-harness/AGENTS.md").is_file():
            raise ValueError(f"Install .ai-harness in {project} first.")
        with connected(project):
            print(f"Connected project clients: {project}")
    except (ValueError, OSError) as exc:
        sys.exit(f"Setup interrupted: {exc}")
