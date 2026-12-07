#!/bin/sh
# Update an installed harness from the shared GitHub snapshot.
set -eu
if [ ! -d .ai-harness ] || [ -L .ai-harness ]; then
    echo "Run update.sh from a project with an installed .ai-harness directory." >&2
    exit 1
fi
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else "Python 3.9 or newer is required.")'
stage=$(mktemp -d "${TMPDIR:-/tmp}/ai-harness-update.XXXXXXXX")
trap 'rm -rf "$stage"' 0
trap 'exit 1' HUP INT TERM
curl -fsSL https://codeload.github.com/Ryllaz/ai-project-scaffold/tar.gz/refs/heads/main -o "$stage/template.tar.gz"
mkdir "$stage/project"
tar -xzf "$stage/template.tar.gz" --strip-components=1 -C "$stage/project"
python3 -B "$stage/project/.ai-harness/update.py" "$@"
