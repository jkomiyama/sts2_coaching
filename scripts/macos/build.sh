#!/bin/bash
# Builds the mod against the installed game into dist/Sts2Coach:  bash scripts/macos/build.sh [--game folder] [--test]
# --test also builds the driver of tests/play_in_game.py. Needs the .NET 9 SDK (in PATH, or in tools/dotnet).
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"
game=""; test=""
while [ $# -gt 0 ]; do
    case "$1" in --game) value "$@"; game="$2"; shift 2 ;; --test) test=1; shift ;; *) die "unknown option $1" ;; esac
done
if [ -x "$ROOT/tools/dotnet/dotnet" ]; then export DOTNET_ROOT="$ROOT/tools/dotnet" PATH="$ROOT/tools/dotnet:$PATH"; fi
command -v dotnet >/dev/null || die 'the .NET 9 SDK was not found'
find_game "$game"
dlls="$APP/Contents/Resources/data_sts2_macos_arm64"; refs="$ROOT/mod/refs"; public="$refs/sts2.publicized.dll"; dist="$ROOT/dist/Sts2Coach"
mkdir -p "$refs"
sha="$(shasum -a 256 "$dlls/sts2.dll" | cut -d' ' -f1)"
if [ ! -f "$public" ] || ! grep -qs "$sha" "$public.info.txt"; then dotnet run --project "$ROOT/scripts/publicizer" -c Release -- "$dlls/sts2.dll" "$public"; fi
cp "$dlls/GodotSharp.dll" "$dlls/0Harmony.dll" "$refs/"
dotnet build "$ROOT/mod/Sts2Coach.csproj" -c Release --nologo -v quiet -p:PathMap="$ROOT=/_"   # (no path of this computer in the DLL)
rm -rf "${ROOT:?}/dist/Sts2Coach"; mkdir -p "$dist/vocab"
cp "$ROOT/mod/bin/Release/net9.0/Sts2Coach.dll" "$ROOT/mod/Sts2Coach.json" "$dist/"
cp "$ROOT/vocab/vocab.json" "$ROOT/vocab/catalog.json" "$ROOT/vocab/fair-localization-eng.json" "$dist/vocab/"
cp -R "$ROOT/third_party_licenses" "$dist/licenses"
if [ -n "$test" ]; then
    driver="$ROOT/tests/game_driver"; mkdir -p "$driver/obj"
    dotnet run --project "$ROOT/scripts/publicizer" -c Release -- "$dist/Sts2Coach.dll" "$driver/obj/Sts2Coach.publicized.dll"
    dotnet build "$driver/CoachTest.csproj" -c Release --nologo -v quiet
fi
echo "built $dist"
