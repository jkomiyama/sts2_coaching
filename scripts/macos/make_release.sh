#!/bin/bash
# Builds the mod and packs dist/release/Sts2Coach-<mod version>-game<game version>-macos-arm64.zip and its .sha256:
#   bash scripts/macos/make_release.sh [--game folder]
# The zip holds no model, no Python and nothing of the game's program: install.sh downloads the first two.
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"
game=""
while [ $# -gt 0 ]; do
    case "$1" in --game) value "$@"; game="$2"; shift 2 ;; *) die "unknown option $1" ;; esac
done
find_game "$game"
game_version="$(json "$APP/Contents/Resources/release_info.json" version)"
bash "$ROOT/scripts/macos/build.sh" --game "$APP"
name="Sts2Coach-$(json "$ROOT/mod/Sts2Coach.json" version)-game${game_version#v}-macos-arm64"
out="$ROOT/dist/release"; stage="$out/$name"
rm -rf "${ROOT:?}/dist/release/${name:?}" "${ROOT:?}/dist/release/${name:?}.zip"; mkdir -p "$stage/dist" "$stage/scripts/macos"
cp "$ROOT/install.sh" "$ROOT/update.sh" "$ROOT/uninstall.sh" "$ROOT/model_source.json" "$ROOT/README.md" "$ROOT/LICENSE" "$stage/"
cp "$ROOT/scripts/requirements.txt" "$stage/scripts/"
cp "$ROOT/scripts/macos/common.sh" "$ROOT/scripts/macos/fetch_model.sh" "$stage/scripts/macos/"
cp -R "$ROOT/dist/Sts2Coach" "$stage/dist/"
for d in server vocab third_party_licenses; do rsync -a --exclude __pycache__ --exclude .DS_Store "$ROOT/$d" "$stage/"; done
if find "$stage" \( -name '*.pt' -o -name '*.pck' -o -name '*.dylib' -o -name '*.dll' ! -name Sts2Coach.dll \) | grep .; then die 'these files must not be in a release'; fi
(cd "$out" && zip -qrX "$name.zip" "$name" && shasum -a 256 "$name.zip" > "$name.zip.sha256")
echo "made $stage.zip ($(du -h "$stage.zip" | cut -f1 | tr -d ' '))"
