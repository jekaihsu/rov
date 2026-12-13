#!/bin/sh
# Start from Finder or a terminal in any directory.
missing="Install Python 3.11 or newer with venv, then run PLAY.command again."
prompt="Press Enter to close. "
cd "$(dirname "$0")" || exit 1
trap 'exit 0' INT
status=missing
for interpreter in python3 python; do
    if "$interpreter" -I -c "raise SystemExit(__import__('sys').version_info < (3, 11))" 2>/dev/null; then
        "$interpreter" -I -u simulator/playtest_setup.py
        status=$?
        if [ "$status" -eq 0 ]; then
            exit 0
        fi
        break
    fi
done
if [ "$status" = missing ]; then
    echo "$missing" >&2
fi
if [ -t 0 ]; then
    printf '%s' "$prompt"
    read -r answer
fi
exit 1
