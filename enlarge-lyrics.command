#!/bin/bash
set -euo pipefail

report_error() {
    status=$?
    trap - ERR
    osascript <<'APPLESCRIPT'
display alert "The score could not be processed" message "The launcher stopped with an error. The revised PDF may not have been created. Please check the error message in the Terminal window and share it when asking for help." as critical
APPLESCRIPT
    exit "$status"
}
trap report_error ERR

cd -- "$(dirname -- "$0")"

if [[ -x .venv/bin/python ]]; then
    python=.venv/bin/python
elif [[ -x .lyrics-venv/bin/python ]]; then
    python=.lyrics-venv/bin/python
else
    printf '%s\n' 'Error: No Python environment found. Follow the Setup steps in README.md.' >&2
    exit 1
fi

input=$(osascript <<'APPLESCRIPT'
try
    return POSIX path of (choose file with prompt "Choose an original score PDF to enlarge its Alto lyrics:" of type {"com.adobe.pdf"})
on error messageText number errorNumber
    if errorNumber is -128 then return ""
    error messageText number errorNumber
end try
APPLESCRIPT
)
if [[ -z "$input" ]]; then
    exit 0
fi

name=$(basename -- "${input%.*}")
title=$("$python" -c 'import sys; from enlarge_alto_lyrics import initial_capitals; print(initial_capitals(sys.argv[1]))' "$name")
stem="$(dirname -- "$input")/$title - Alto Lyrics Extra Large Highlighted - $(date '+%Y-%m-%d %H-%M-%S')"
output="$stem.pdf"
number=2
while [[ -e "$output" ]]; do
    output="$stem ($number).pdf"
    number=$((number + 1))
done

"$python" enlarge_alto_lyrics.py "$input" \
    --highlight --width 1.05 \
    --page-number-size 32 --bar-number-size 32 --bar-number-color pink \
    "$@" --output "$output"
open -a Preview "$output"
open -R "$output"
