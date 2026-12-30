# Shared by the macOS scripts (sourced; works with the bash 3.2 of macOS).
# Every rm names its target with ${variable:?}: an empty variable stops the script instead of widening what is removed.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
DATA="${HOME:?}/Library/Application Support/Sts2Coach"   # the mod's settings and logs (.NET's LocalApplicationData)
RUNTIME="$DATA/runtime"                                  # the AI: server, vocabulary, Python and model
PYTHON="$RUNTIME/.venv/bin/python"

die() { echo "error: $*" >&2; exit 1; }
value() { [ $# -ge 2 ] || die "$1 needs a value"; }
json() { plutil -extract "$2" raw -o - "$1"; }       # json <file> <key>

# find_game [folder]: sets APP (SlayTheSpire2.app) and MODS (the game's mods folder)
find_game() {
    local steam="$HOME/Library/Application Support/Steam" base dir
    APP=""
    while IFS= read -r base; do
        for dir in "$base" "$base/SlayTheSpire2.app"; do
            if [ -z "$APP" ] && [ -f "$dir/Contents/Resources/release_info.json" ] && [ -d "$dir/Contents/MacOS" ]; then APP="$(cd "$dir" && pwd)"; fi
        done
    done < <(if [ -n "${1:-}" ]; then echo "$1"; else
        echo "$steam/steamapps/common/Slay the Spire 2"
        [ ! -f "$steam/steamapps/libraryfolders.vdf" ] || sed -nE 's|^[[:space:]]*"path"[[:space:]]+"(.*)"[[:space:]]*$|\1/steamapps/common/Slay the Spire 2|p' "$steam/steamapps/libraryfolders.vdf"
    fi)
    [ -n "$APP" ] || die 'Slay the Spire 2 was not found. Give its folder with --game "folder of the game".'
    MODS="$APP/Contents/MacOS/mods"
}

game_must_be_closed() {
    local running; running="$(ps -axo command=)"
    case "$running" in *"$APP/Contents/MacOS/"*) die 'Close the game first.' ;; esac
}
