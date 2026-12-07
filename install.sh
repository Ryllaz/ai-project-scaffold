#!/bin/sh
# Install a personalized workspace under the current project's .ai-harness/.
set -eu

if [ -e .ai-harness ] || [ -L .ai-harness ]; then
    echo "Installation path .ai-harness already exists. For an installed scaffold, run python3 .ai-harness/init.py." >&2
    exit 1
fi
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else "Python 3.9 or newer is required.")'
stage=$(mktemp -d "${TMPDIR:-/tmp}/ai-harness.XXXXXXXX")
trap 'rm -rf "$stage"' 0
trap 'exit 1' HUP INT TERM

curl -fsSL https://codeload.github.com/Ryllaz/ai-project-scaffold/tar.gz/refs/heads/main -o "$stage/template.tar.gz"
mkdir "$stage/project"
tar -xzf "$stage/template.tar.gz" --strip-components=1 -C "$stage/project"
if [ ! -f "$stage/project/.ai-harness/init.py" ]; then
    echo "Unexpected template archive." >&2
    exit 1
fi

python3 -B "$stage/project/.ai-harness/init.py" "$PWD" "$@"
