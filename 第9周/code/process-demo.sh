#!/usr/bin/env bash
uname -s
printf '%s\n' "$BASH_VERSION"
printf '\n[exec]\n'
bash -c 'echo before; exec bash -c "echo replacement"; echo after'
echo caller-continues
printf '\n[wait]\n'
(exit 7) &
child=$!
:
printf 'last_command=%s\n' "$?"
wait "$child"
printf 'child_exit=%s\n' "$?"
