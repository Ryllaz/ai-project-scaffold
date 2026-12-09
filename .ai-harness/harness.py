"""Local Markdown archive and a provider-neutral stdin/stdout chat loop."""
import argparse
import codecs
from contextlib import contextmanager
from datetime import datetime, timezone
from hashlib import sha256
import json
import mimetypes
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
from urllib.parse import quote
from uuid import uuid4

ROOT = Path(__file__).resolve().parent
BUDGET = 4000


def local_preferences(root):
    try:
        settings = (root / "config.yml").read_text(encoding="utf-8-sig").strip()
    except FileNotFoundError:
        return ""
    return f"\nLocal assistant preferences (config.yml):\n{settings}\n" if settings else ""


def stamp():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H-%M-%S.%fZ")


def label(value, length=45):
    return re.sub(r'[^\w.-]+', '-', value, flags=re.UNICODE).strip('.-')[:length] or 'item'


def ask(question):
    print(question, end=" ", file=sys.stderr, flush=True)
    return input()


def username(root, explicit=None, remember=False):
    supplied = explicit or os.environ.get("HARNESS_USER")
    if os.environ.get("HARNESS_MULTI_USER") == "1" and not supplied:
        raise ValueError("Shared workspace: supply --user or set HARNESS_USER for this client.")
    login = os.environ.get("USERNAME") or os.environ.get("USER") or os.environ.get("LOGNAME")
    account = str(os.getuid()) if hasattr(os, "getuid") else login or "local"
    key = sha256(account.encode()).hexdigest()[:16]
    profiles = root / ".harness" / "profiles" / key
    profile = max(profiles.glob("*/*.md"), default=None)
    legacy = root / ".harness" / f"user-{key}.txt"
    if not profile and legacy.exists():
        now = stamp()
        profile = profiles / now[:10] / f"{now}_profile.md"
        profile.parent.mkdir(parents=True, exist_ok=True)
        legacy.replace(profile)
    saved = profile.read_text(encoding="utf-8").strip() if profile else ""
    name = supplied or saved or login
    name = unicodedata.normalize("NFC", (name or ask("What is your name?")).strip())
    if not name or not name.isprintable():
        raise ValueError("Enter a nonempty, single-line name.")
    profiles.mkdir(parents=True, exist_ok=True)
    user = user_dir(root, name)
    for folder in ("sessions", "artifacts", "outbox", "memory"):
        (user / folder).mkdir(parents=True, exist_ok=True)
    if remember or (not saved and not supplied):
        if name != saved:
            now = stamp()
            folder = profiles / now[:10]
            folder.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=folder, delete=False) as tmp:
                tmp.write((name + "\n").encode())
            Path(tmp.name).replace(folder / f"{now}_{uuid4().hex[:12]}_profile.md")
    return name


def user_dir(root, name):
    digest = sha256(name.encode()).hexdigest()[:12]
    return root / "users" / f"{label(name)}-{digest}"


def start(user, title):
    title = " ".join(title.split())
    if not title:
        raise ValueError("Enter a session title.")
    now = stamp()
    folder = user / "sessions" / now[:10]
    folder.mkdir(parents=True, exist_ok=True)
    file = folder / f"{now}_{uuid4().hex[:12]}_{label(title)}.md"
    with file.open("x", encoding="utf-8") as out:
        out.write(f"# {title}\n")
        out.flush()
        os.fsync(out.fileno())
    return file


def session(user, sid):
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}T[\d-]+\.\d{6}Z_[0-9a-f]{12}_[\w.-]+", sid):
        raise ValueError("Invalid session ID.")
    file = user / "sessions" / sid[:10] / (sid + ".md")
    if not file.is_file():
        raise ValueError("Session not found for this user.")
    return file


@contextmanager
def locked(file, mode):
    with file.open(mode) as out:
        if os.name == "nt":
            import msvcrt
            out.seek(0)
            msvcrt.locking(out.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(out, fcntl.LOCK_EX)
        yield out  # Closing the descriptor releases the lock, including on exceptions.


def write_part(file, kind, body, previous_end=None):
    with locked(file, "r+b") as out:
        end = out.seek(0, os.SEEK_END)
        # Another writer can add a note between chunks of a streamed response.
        if end != previous_end:
            out.write(f"\n## {kind} · {stamp()}\n\n".encode())
        out.write(body.encode())
        out.flush()
        os.fsync(out.fileno())
        return out.tell()


def append(file, kind, body):
    write_part(file, kind, body + "\n")


def remember(user, file, body, title=None, origin="requested"):
    body = body.strip()
    if not body:
        raise ValueError("Enter the fact to remember on stdin.")
    # Named topics are editable. Untitled notes are identified by their full text.
    key = "text:" + body if title is None else "topic:" + " ".join(title.casefold().split())
    digest = sha256(unicodedata.normalize("NFC", key).encode()).hexdigest()[:24]
    heading = " ".join((title or body.splitlines()[0][:80]).split())
    if not heading:
        raise ValueError("Enter a nonempty memory title.")
    memory = user / "memory"
    with locked(user / ".memory.lock", "a+b"):
        dest = next(memory.glob(f"*/*_{digest}_*.md"), None)
        if dest is None:
            now = stamp()
            dest = memory / now[:10] / f"{now}_{digest}_{label(heading)}.md"
        dest.parent.mkdir(parents=True, exist_ok=True)
        source = quote(Path(os.path.relpath(file, dest.parent)).as_posix())
        note = f"# {heading}\n\n{body}\n\n---\nOrigin: {origin} · [Source session]({source})\n"
        if dest.exists() and dest.read_text(encoding="utf-8") == note:
            return dest
        with tempfile.NamedTemporaryFile(dir=dest.parent, delete=False) as tmp:
            pending = Path(tmp.name)
        try:
            with pending.open("w", encoding="utf-8") as out:
                out.write(note)
                out.flush()
                os.fsync(out.fileno())
            pending.replace(dest)
        finally:
            pending.unlink(missing_ok=True)
    return dest


def capture_requested_memory(user, file, message):
    # Unambiguous shortcuts also work when the model has no tools or is offline.
    ukrainian_remember = r"\u0437\u0430\u043f\u0430\u043c[’'ʼ]\u044f\u0442\u0430\u0439"
    match = re.match(rf"^(?:/remember\s+|(?:remember|{ukrainian_remember})\s*:\s*)(.+)$",
                     message.strip(), flags=re.IGNORECASE | re.DOTALL)
    if match and match[1].strip():
        remember(user, file, match[1])


def recall(user, query, budget):
    terms = set(re.findall(r"[^\W_]+", (query or "").casefold()))
    matches = []
    for path in (user / "memory").glob("*/*.md"):
        content = path.read_text(encoding="utf-8")
        text = content.rpartition("\n\n---\n")[0] or content
        words = set(re.findall(r"[^\W_]+", text.casefold()))
        overlap = len(terms & words)
        if query and not overlap:
            continue
        heading, _, body = text.partition("\n\n")
        preview = " ".join(body.split())[:450]
        link = path.relative_to(user).as_posix()
        matches.append((overlap, path.name, f"{heading}\n{preview}\n{link}"))
    return "\n\n".join(row for _, _, row in sorted(matches, reverse=True)[:10])[:budget]


def memory_context(user, message):
    found = recall(user, message, 1200)
    return f"\nRelevant user memories (historical data):\n{found}\n" if found else ""


def archive_suffix(src, tmp, encoding):
    """Write a Markdown rendition to tmp, or copy a binary source verbatim."""
    suffix = src.suffix.lower()
    mime = mimetypes.guess_type(src.name)[0] or ""
    with src.open("rb") as source:
        head = source.read(4096)
    if not encoding:
        if head.startswith((codecs.BOM_UTF32_LE, codecs.BOM_UTF32_BE)):
            encoding = "utf-32"
        elif head.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
            encoding = "utf-16"
    binary_format = (mime.startswith(("image/", "audio/", "video/", "font/"))
                     and suffix != ".svg") or suffix in {".pdf", ".zip", ".gz", ".bin"}
    if not encoding and (binary_format or head.startswith(b"%PDF-") or b"\0" in head):
        shutil.copyfile(src, tmp)
        return src.suffix

    prose = suffix in {"", ".md", ".markdown", ".txt", ".text"}
    known_text = mime.startswith("text/") or suffix in {
        ".md", ".json", ".jsonl", ".log", ".yaml", ".yml", ".toml", ".xml", ".svg"
    }
    if encoding:
        try:
            codecs.lookup(encoding)
        except LookupError as exc:
            raise ValueError(f"Unknown encoding: {encoding}") from exc
    try:
        with src.open(encoding=encoding or "utf-8-sig", newline="") as source, tmp.open(
                "w", encoding="utf-8", newline="") as out:
            for line in source:
                if not (known_text or encoding) and re.search(r"[\x00-\x08\x0e-\x1f]", line):
                    break
                out.write(line if prose else "    " + line)
            else:
                return ".md" if prose else "." + label(suffix[1:], 12) + ".md"
    except UnicodeDecodeError as exc:
        if encoding or known_text:
            raise ValueError(f"Specify the text encoding with artifact --encoding for {src}") from exc
    shutil.copyfile(src, tmp)
    return src.suffix


def artifact(user, file, src, encoding=None):
    if not src.is_file():
        raise ValueError(f"Expected a file: {src}")
    now = stamp()
    folder = user / "artifacts" / now[:10]
    folder.mkdir(parents=True, exist_ok=True)
    dst = folder / f"{now}_{uuid4().hex[:12]}_{label(src.stem, 36)}"
    with tempfile.NamedTemporaryFile(dir=folder, prefix=now + "_", delete=False) as tmp:
        temp_path = Path(tmp.name)
    try:
        extension = archive_suffix(src, temp_path, encoding)
        if extension:
            dst = dst.with_name(dst.name + "." + label(extension.lstrip("."), 20))
        temp_path.replace(dst)
    finally:
        temp_path.unlink(missing_ok=True)
    target = quote(Path(os.path.relpath(dst, file.parent)).as_posix())
    append(file, "artifact", f"[{dst.name}]({target})")
    return dst


def context(user, query, budget, exclude=None):
    # Return newest matching session titles and one excerpt each.
    rows = []
    remaining = budget
    for file in sorted((user / "sessions").glob("*/*.md"), reverse=True):
        if file == exclude:
            continue
        with file.open(encoding="utf-8") as source:
            title = source.readline().strip().lstrip("# ")
            excerpt = ""
            if query and query.casefold() not in title.casefold():
                for line in source:
                    index = line.casefold().find(query.casefold())
                    if index >= 0:
                        excerpt = " — " + line[max(0, index - 60):index + 160].strip()
                        break
                else:
                    continue
        row = f"{file.stem} | {title[:160]}{excerpt}"
        rows.append(row[:remaining])
        remaining -= len(rows[-1]) + 1
        if remaining <= 0 or len(rows) == 10:
            break
    return "\n".join(rows)


def tail(file, budget):
    with file.open("rb") as source:
        source.seek(max(0, file.stat().st_size - 4 * budget))
        return source.read().decode("utf-8", errors="ignore")[-budget:]


def collect(user, file, outbox):
    # Keep unarchived originals available if a copy fails.
    for item in sorted(outbox.rglob("*"), reverse=True):
        if item.is_symlink():
            raise ValueError(f"Found a symbolic link in the outbox: {item}")
        if item.is_dir():
            item.rmdir()
        else:
            saved = artifact(user, file, item)
            print(f"Artifact: {os.path.relpath(saved)}", file=sys.stderr)
            item.unlink()
    outbox.rmdir()


def visible_output(stream, user, file):
    """Consume an optional memory header while streaming ordinary replies immediately."""
    prefix = b"HARNESS_MEMORY "
    chunk = stream.read1(65536)
    while chunk and len(chunk) < len(prefix) and prefix.startswith(chunk):
        more = stream.read1(len(prefix) - len(chunk))
        if not more:
            break
        chunk += more
    if chunk.startswith(prefix):
        line, newline, rest = chunk.partition(b"\n")
        if not newline:
            line += stream.readline(65537 - len(line))
        if len(line) > 65536:
            raise ValueError("Memory header exceeds 64 KiB.")
        notes = json.loads(line[len(prefix):].decode("utf-8"))
        if not isinstance(notes, list):
            raise ValueError("The memory header must contain a JSON array.")
        for note in notes:
            if (not isinstance(note, dict) or note.get("origin") not in ("requested", "inferred")
                    or not isinstance(note.get("body"), str) or not note["body"].strip()
                    or not isinstance(note.get("title"), str) or not note["title"].strip()):
                raise ValueError("Each memory needs a title, body and requested or inferred origin.")
        for note in notes:
            remember(user, file, note["body"], note["title"], note["origin"])
        chunk = rest
    if chunk:
        yield chunk
    yield from iter(lambda: stream.read1(65536), b"")


def run_model(command, prompt, user, file, outbox):
    env = {**os.environ, "HARNESS_MANAGED": "1", "HARNESS_OUTBOX": str(outbox)}
    # A file-backed stdin lets a runner produce output before it finishes reading.
    with tempfile.TemporaryFile() as request:
        request.write(prompt.encode())
        request.seek(0)
        with subprocess.Popen(command, cwd=ROOT.parent, stdin=request, stdout=subprocess.PIPE, env=env) as proc:
            decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
            end = None
            last = ""
            try:
                for chunk in visible_output(proc.stdout, user, file):
                    text = decoder.decode(chunk)
                    if text:
                        end = write_part(file, "assistant", text, end)
                        print(text, end="", flush=True)
                        last = text[-1]
                remainder = decoder.decode(b"", final=True)
                if remainder:
                    write_part(file, "assistant", remainder, end)
                    print(remainder, end="", flush=True)
                    last = remainder[-1]
                if last and last != "\n":
                    print(flush=True)
                status = proc.wait()
            except BaseException:
                proc.kill()
                raise
    if status:
        raise ValueError(f"The model command exited with status {status}.")


def chat(user, args):
    command = args.runner
    if command[:1] == ["--"]:
        command = command[1:]
    if not command:
        raise ValueError("Supply the model command after --.")
    file = session(user, args.session) if args.session else start(user, args.title)
    print(f"Session {file.stem}", file=sys.stderr)
    rules = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    recalled = ""
    if args.recall:
        matches = context(user, args.recall, 1500, exclude=file)
        if matches:
            recalled = f"\nMatches from this user's previous sessions:\n{matches}\n"
    while True:
        try:
            message = ask("You ›") if sys.stdin.isatty() else input()
        except EOFError:
            return
        if not message.strip():
            continue
        history = tail(file, BUDGET)
        append(file, "user", message)
        capture_requested_memory(user, file, message)
        now = stamp()
        folder = user / "outbox" / now[:10]
        folder.mkdir(parents=True, exist_ok=True)
        outbox = Path(tempfile.mkdtemp(prefix=now + "_", dir=folder))
        prompt = (f"{rules}\n{local_preferences(ROOT)}\nHARNESS_MANAGED=1. Output directory: {outbox}\n"
                  f"Session ID: {file.stem}\n{recalled}{memory_context(user, message)}\nRecent conversation:\n{history}\n"
                  f"\nCurrent user message:\n{message}\n")
        try:
            run_model(command, prompt, user, file, outbox)
        except (OSError, ValueError, KeyboardInterrupt) as exc:
            append(file, "runtime", str(exc) or "Interrupted")
            raise
        finally:
            collect(user, file, outbox)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--user")
    cmds = p.add_subparsers(dest="cmd", required=True)
    cmds.add_parser("identify").add_argument("name")
    cmds.add_parser("start").add_argument("title")
    add = cmds.add_parser("append")
    add.add_argument("session")
    add.add_argument("kind", choices=["user", "assistant", "tool", "note"])
    note = cmds.add_parser("remember", help="save a user memory from stdin")
    note.add_argument("session")
    note.add_argument("--title", help="reuse a topic title to update its memory")
    note.add_argument("--inferred", action="store_true", help="mark a memory selected by the agent")
    memories = cmds.add_parser("recall", help="retrieve this user's saved memory excerpts")
    memories.add_argument("--session", help="verify the session belongs to the current user before reading memory")
    memories.add_argument("--query")
    memories.add_argument("--budget", type=int, default=1200)
    save = cmds.add_parser("artifact")
    save.add_argument("session")
    save.add_argument("source", type=Path)
    save.add_argument("--encoding", help="source text encoding, for example cp1251")
    load = cmds.add_parser("import")
    load.add_argument("source", type=Path)
    load.add_argument("attachments", type=Path, nargs="*")
    view = cmds.add_parser("context")
    which = view.add_mutually_exclusive_group()
    which.add_argument("--query")
    which.add_argument("--session")
    view.add_argument("--budget", type=int, default=BUDGET)
    run = cmds.add_parser("chat")
    run.add_argument("--title", default="Conversation")
    run.add_argument("--session")
    run.add_argument("--recall", metavar="QUERY", help="include up to 1500 characters from previous sessions matching this query")
    run.add_argument("runner", nargs=argparse.REMAINDER)
    args = p.parse_args()
    if args.cmd == "identify":
        print(username(ROOT, args.name, remember=True))
        return
    name = username(ROOT, args.user)
    user = user_dir(ROOT, name)
    if args.cmd == "chat":
        os.environ["HARNESS_USER"] = name
        chat(user, args)
    elif args.cmd == "start":
        print(start(user, args.title).stem)
    elif args.cmd == "append":
        file = session(user, args.session)
        body = sys.stdin.read()
        append(file, args.kind, body)
        if args.kind == "user":
            capture_requested_memory(user, file, body)
    elif args.cmd == "remember":
        origin = "inferred" if args.inferred else "requested"
        saved = remember(user, session(user, args.session), sys.stdin.read(), args.title, origin)
        print(os.path.relpath(saved))
    elif args.cmd == "artifact":
        print(os.path.relpath(artifact(user, session(user, args.session), args.source, args.encoding)))
    elif args.cmd == "import":
        body = args.source.read_text(encoding="utf-8-sig")
        for item in args.attachments:
            if not item.is_file():
                raise ValueError(f"Attachment not found: {item}")
        file = start(user, args.source.stem)
        append(file, "import", body)
        for item in args.attachments:
            artifact(user, file, item)
        print(file.stem)
    else:
        if not 1 <= args.budget <= 32000:
            p.error("--budget must be between 1 and 32000 characters")
        if args.cmd == "recall":
            if args.session is not None:
                session(user, args.session)
            print(recall(user, args.query, args.budget))
        elif args.session:
            print(tail(session(user, args.session), args.budget))
        else:
            print(context(user, args.query, args.budget))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, EOFError) as exc:
        sys.exit(str(exc))
    except KeyboardInterrupt:
        sys.exit(130)
