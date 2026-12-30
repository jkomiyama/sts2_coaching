#!/bin/bash
# Takes the coach out:  bash uninstall.sh [--game "folder of the game"] [--purge]
# Removes the game's mods/Sts2Coach and the AI (~/Library/Application Support/Sts2Coach/runtime); --purge also removes your settings and logs.
source "$(dirname "${BASH_SOURCE[0]}")/scripts/macos/common.sh"
game=""; purge=""
while [ $# -gt 0 ]; do
    case "$1" in
        --game) value "$@"; game="$2"; shift 2 ;;
        --purge) purge=1; shift ;;
        -h|--help) sed -n '2,3s/^# \{0,1\}//p' "${BASH_SOURCE[0]}"; exit 0 ;;
        *) die "unknown option $1" ;;
    esac
done
if (find_game "$game") 2>/dev/null; then
    find_game "$game"; game_must_be_closed
    rm -rf "${MODS:?}/Sts2Coach"
    rmdir "$MODS" 2>/dev/null || true   # (only when no other mod is there)
    echo "removed $MODS/Sts2Coach"
elif [ -n "$game" ]; then die "Slay the Spire 2 was not found in $game"
else echo 'the game was not found: only the AI is removed' >&2; fi
rm -rf "${DATA:?}/runtime"
if [ -n "$purge" ]; then rm -rf "${HOME:?}/Library/Application Support/Sts2Coach"; echo "removed $DATA"
else echo "removed $RUNTIME (your settings and logs stay in $DATA; --purge removes them, too)"; fi
