"""Apply an upstream workspace snapshot to an installed project."""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import zipfile

sys.dont_write_bytecode = True
from connect import (CLIENTS, SKILL_FILES, connected, ensure_directory, is_link, missing_skill_links,
                     project_changes, read_file, windows_skill_changes)
from harness import locked

SOURCE = Path(__file__).resolve().parent
RECEIPT = "template-state.md"
PROGRAMS = ("init.py", "connect.py", "harness.py", "hooks.py", "update.py",
            "GUIDE.md", "config.example.yml", "legacy-hashes.md")


def managed_files():
    return [*map(Path, PROGRAMS), Path("CLAUDE.md"), Path("GEMINI.md"), Path("AGENTS.md"),
            *(Path("templates") / f"{c}.json" for c in CLIENTS),
            *(Path("skills") / name for name in SKILL_FILES)]


def role_parts(data):
    start, end = b"<!-- role -->", b"<!-- /role -->"
    if data.count(start) != 1 or data.count(end) != 1 or data.index(start) >= data.index(end):
        raise ValueError("AGENTS.md needs one ordered pair of role markers. Keep the role when resolving this file.")
    before, rest = data.split(start)
    role, after = rest.split(end)
    return before + start, role, end + after


def fingerprint(path, data):
    if path == Path("AGENTS.md"):
        before, _, after = role_parts(data)
        data = before + after
    return sha256(data).hexdigest()


def receipt(snapshot):
    lines = [f"{fingerprint(path, data)}  {path.as_posix()}" for path, data in sorted(snapshot.items())]
    return ("# Installed template fingerprints\n\n```text\n" + "\n".join(lines) + "\n```\n").encode()


def snapshot():
    return {path: (SOURCE / path).read_bytes() for path in managed_files()}


def fingerprints(document):
    result = {}
    text = document.decode("utf-8")
    blocks = re.findall(r"(?ms)^```text\n(.*?)^```$", text)
    if len(blocks) != 1 or not blocks[0].strip():
        raise ValueError("Invalid template fingerprint list.")
    for line in blocks[0].splitlines():
        match = re.fullmatch(r"([a-f0-9]{64})  (.+)", line)
        if not match:
            raise ValueError("Invalid template fingerprint entry.")
        digest, name = match.groups()
        result.setdefault(Path(name), set()).add(digest)
    return result


def plan_update(workspace):
    upstream = snapshot()
    receipt_path = workspace / RECEIPT
    recorded = read_file(receipt_path)
    known = fingerprints(recorded if recorded is not None else upstream[Path("legacy-hashes.md")])
    changes, conflicts, kept = [], [], []
    legacy_ignore = Path(".gitignore")
    ignore_path = workspace / legacy_ignore
    if legacy_ignore in known and not is_link(ignore_path) and ignore_path.is_file():
        original = ignore_path.read_bytes()
        baseline = known[legacy_ignore]
        if {sha256(original).hexdigest(), sha256(original.replace(b"\r\n", b"\n")).hexdigest()} & baseline:
            changes.append((ignore_path, original, None))
        else:
            kept.append(legacy_ignore)
    old_hooks = {}
    new_hooks = {}
    for relative, remote in upstream.items():
        path = workspace / relative
        for name in relative.parents:
            parent = workspace / name
            if is_link(parent) or (parent.exists() and not parent.is_dir()):
                raise ValueError(f"Expected a directory inside the workspace: {parent}")
        local = read_file(path)
        new_hash = fingerprint(relative, remote)
        base = known.get(relative, set())
        updated = remote
        if local is not None:
            baseline = fingerprint(relative, local) in base
            if relative == Path("AGENTS.md"):
                prefix, _, suffix = role_parts(remote)
                updated = prefix + role_parts(local)[1] + suffix
                # Older Windows installers wrote shared instructions with CRLF.
                baseline |= fingerprint(relative, local.replace(b"\r\n", b"\n")) in base
            if local != updated and not baseline:
                if ((new_hash in base and (recorded is not None or len(base) == 1))
                        or (relative == Path("AGENTS.md") and local.startswith(updated))):
                    updated = local
                    kept.append(relative)
                else:
                    conflicts.append(relative)
            if relative.parent == Path("templates") and local != updated and baseline:
                old_hooks[relative.stem] = json.loads(local)
        if relative.parent == Path("templates"):
            new_hooks[relative.stem] = json.loads(updated)
        if local != updated:
            changes.append((path, local, updated))
    if conflicts:
        names = "\n".join(f"  .ai-harness/{path}" for path in conflicts)
        raise ValueError("Local and upstream content differ. Reconcile these files with the template, "
                         f"then retry. Your files have been preserved.\n{names}")
    current = receipt(upstream)
    if current != recorded:
        changes.append((receipt_path, recorded, current))
    return changes, kept, old_hooks, new_hooks


def backup(project, changes, links):
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H-%M-%S.%fZ")
    folder = project / ".ai-harness/.harness/updates" / stamp[:10]
    ensure_directory(folder, project, [])
    file = tempfile.NamedTemporaryFile(prefix=stamp + "_", suffix=".zip", dir=folder, delete=False)
    archive = Path(file.name)
    try:
        with file:
            with zipfile.ZipFile(file, "w", zipfile.ZIP_DEFLATED) as output:
                new = [link.relative_to(project) for link, _ in links]
                for path, original, _ in changes:
                    relative = path.relative_to(project)
                    if original is None:
                        new.append(relative)
                    else:
                        entry = zipfile.ZipInfo.from_file(path, arcname=f"before/{relative.as_posix()}")
                        output.writestr(entry, original, zipfile.ZIP_DEFLATED)
                inventory = "# Paths introduced by this update\n\n" + "".join(f"- `{p}`\n" for p in new)
                output.writestr("added-paths.md", inventory)
            file.flush()
            os.fsync(file.fileno())
    except BaseException:
        archive.unlink(missing_ok=True)
        raise
    return archive.relative_to(project)


@contextmanager
def update_lock(project, workspace, preview):
    if os.name == "nt":
        if preview:
            yield
            return
        state = workspace / ".harness"
        ensure_directory(state, project, [])
        path = state / "update.lock"
        if is_link(path):
            raise ValueError(f"Expected a regular lock file at {path}")
        with locked(path, "a+b"):
            yield
        return

    import fcntl

    lock = os.open(workspace, os.O_RDONLY)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield
    finally:
        os.close(lock)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="preview changes without writing to the project")
    args = parser.parse_args()
    project = Path.cwd()
    workspace = project / ".ai-harness"
    if workspace == SOURCE:
        parser.error("Use update.cmd or update.sh to download the upstream snapshot.")
    if is_link(workspace) or not workspace.is_dir() or not all(
            read_file(workspace / name) is not None for name in ("init.py", "hooks.py", "harness.py", "AGENTS.md")):
        parser.error("Run from the root of an installed harness project.")
    with update_lock(project, workspace, args.check):
        changes, kept, old_hooks, new_hooks = plan_update(workspace)
        changes = project_changes(project, old_hooks, new_hooks) + changes
        changes += windows_skill_changes(project, workspace)
        links = missing_skill_links(project)
        for path in kept:
            print(f"Keeping local edits: .ai-harness/{path}")
        for path, _, updated in changes:
            if updated is None:
                action = "Would remove" if args.check else "Planned removal"
            else:
                action = "Would update" if args.check else "Planned"
            print(f"{action}: {path.relative_to(project)}")
        for link, _ in links:
            print(f"Register skill: {link.relative_to(project)}")
        if args.check:
            print("Preview complete. No project files written.")
            return
        if changes or links:
            print(f"Recovery archive: {backup(project, changes, links)}", flush=True)
            with connected(project, managed_changes=changes, planned_links=links):
                pass
        print("Harness is up to date.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as exc:
        sys.exit(f"Update stopped: {exc}")
