#!/bin/bash
# Installs or updates the AI coach on a Mac with Apple silicon:  bash install.sh [--game "folder of the game"] [--language jpn]
#   1. the AI's code, Python and PyTorch into ~/Library/Application Support/Sts2Coach/runtime
#   2. the model (about 1 GB, from its author's link)
#   3. the mod into the game's mods/Sts2Coach (nothing else in the game is written)
# Run it again to repair or update; what is there already is not downloaded again.
source "$(dirname "${BASH_SOURCE[0]}")/scripts/macos/common.sh"
game=""; language=""
while [ $# -gt 0 ]; do
    case "$1" in
        --game) value "$@"; game="$2"; shift 2 ;;
        --language) value "$@"; language="$2"; shift 2 ;;
        -h|--help) sed -n '2,6s/^# \{0,1\}//p' "${BASH_SOURCE[0]}"; exit 0 ;;
        *) die "unknown option $1" ;;
    esac
done
case "$language" in ''|auto|eng|jpn|zhs|zht|kor|deu|fra|ita|spa|esp|ptb|rus|pol|tur|tha|ind|ara) ;; *) die "unknown language '$language'" ;; esac
[ "$(sysctl -n hw.optional.arm64 2>/dev/null || true)" = 1 ] || die 'This version is for Macs with Apple silicon (M1 or later).'
find_game "$game"
game_must_be_closed
[ -f "$ROOT/dist/Sts2Coach/Sts2Coach.dll" ] || die 'The prebuilt mod is missing: download the release (not the source code), or run scripts/macos/build.sh.'
version="$(json "$APP/Contents/Resources/release_info.json" version)"
echo "game: $APP ($version)"
made_for="v$(json "$ROOT/dist/Sts2Coach/Sts2Coach.json" min_game_version)"
[ "$version" = "$made_for" ] || echo "warning: the AI and the mod are made for $made_for. With $version the mod may not work, or its advice may be wrong." >&2
mkdir -p "$RUNTIME"
if [ ! -f "$RUNTIME/models/coach-latest-ema.pt" ] && [ "$(df -k "$RUNTIME" | awk 'NR == 2 { print $4 }')" -lt 3000000 ]; then die 'The coach needs about 3 GB of free space.'; fi

for d in server vocab; do rsync -a --delete --exclude __pycache__ "$ROOT/$d/" "$RUNTIME/$d/"; done

export UV_PYTHON_INSTALL_DIR="$RUNTIME/python"
if ! command -v uv >/dev/null; then
    tools="$RUNTIME/tools"; export UV_CACHE_DIR="$RUNTIME/uv-cache"
    if [ ! -x "$tools/uv" ]; then
        echo 'downloading uv (a small Python manager) ...'
        mkdir -p "$tools"; file=uv-aarch64-apple-darwin.tar.gz
        for f in "$file" "$file.sha256"; do curl -fsSL --retry 3 -o "$tools/$f" "https://github.com/astral-sh/uv/releases/latest/download/$f"; done
        [ "$(shasum -a 256 "$tools/$file" | cut -d' ' -f1)" = "$(cut -d' ' -f1 "$tools/$file.sha256")" ] || die 'the download of uv is damaged; try again'
        tar -xzf "$tools/$file" -C "$tools" --strip-components 1
    fi
    export PATH="$tools:$PATH"
fi
echo 'making the Python environment of the AI (some minutes the first time) ...'
"$PYTHON" -c '' 2>/dev/null || uv venv --quiet --clear --managed-python --python 3.12 "$RUNTIME/.venv"
uv pip install --quiet -p "$PYTHON" -r "$ROOT/scripts/requirements.txt"
rm -rf "${RUNTIME:?}/uv-cache"
bash "$ROOT/scripts/macos/fetch_model.sh"

if [ -n "$language" ]; then
    "$PYTHON" - "$DATA/Sts2Coach.config.json" "$language" <<'P'
import json, pathlib, sys
f = pathlib.Path(sys.argv[1])
config = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
f.write_text(json.dumps(dict(config, language=sys.argv[2]), indent=2, ensure_ascii=False), encoding="utf-8")
P
fi
mkdir -p "$MODS"
rm -rf "${MODS:?}/Sts2Coach"
cp -R "$ROOT/dist/Sts2Coach" "$MODS/Sts2Coach"
printf %s "$RUNTIME" > "$MODS/Sts2Coach/server_dir.txt"
echo "installed $MODS/Sts2Coach"
echo 'Start the game. If it asks whether to load mods, agree; the mod is called "AI Coach".'
echo 'This folder is only needed again for update.sh and uninstall.sh.'
