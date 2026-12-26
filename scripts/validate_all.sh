#!/bin/sh
# Validates every case. One process per repository, because cases of one repository share a clone.
# Usage: scripts/validate_all.sh   (exit code 1 if any case fails)
cd "$(dirname "$0")/.." || exit 1
ls cases | sed 's/-[0-9]*$//' | sort -u |
    xargs -P 6 -I{} sh -c 'out=$(bugwitness --backend docker validate cases/{}-[0-9]* 2>&1); code=$?; echo "$out"; exit $code'
