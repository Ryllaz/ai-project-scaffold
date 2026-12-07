#!/bin/sh
# Install the shared snapshot into the current directory, then personalize it.
set -eu

check_directory() {
    for entry in ./* ./.[!.]* ./..?*; do
        [ -e "$entry" ] || [ -L "$entry" ] || continue
        case "$entry" in
            ./.git|"$stage") continue ;;
        esac
        echo "Choose an empty directory. Found $entry." >&2
        exit 1
    done
}

stage=
check_directory
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else "Python 3.9 or newer is required.")'
stage=$(mktemp -d ./.scaffold-install.XXXXXXXX)
trap 'rm -rf "$stage"' 0
trap 'exit 1' HUP INT TERM

curl -fsSL https://codeload.github.com/Ryllaz/ai-project-scaffold/tar.gz/refs/heads/main -o "$stage/template.tar.gz"
mkdir "$stage/project"
tar -xzf "$stage/template.tar.gz" --strip-components=1 -C "$stage/project"
if [ ! -f "$stage/project/init.py" ] || [ -e "$stage/project/.git" ] || [ -L "$stage/project/.git" ]; then
    echo "Unexpected template archive." >&2
    exit 1
fi

check_directory
for entry in "$stage/project"/* "$stage/project"/.[!.]* "$stage/project"/..?*; do
    [ -e "$entry" ] || [ -L "$entry" ] || continue
    mv "$entry" .
done

echo "Template installed. You can repeat setup with python3 init.py."
python3 init.py "$@"
