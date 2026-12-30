#!/bin/bash
# Fetches the newest model from the author's public links (model_source.json: the copy on GitHub, else the one here) and checks it
# before it replaces the old one. The game may be open: the next start uses the new model.
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"
[ -x "$PYTHON" ] || die 'The coach is not installed: run install.sh first.'
models="$RUNTIME/models"; name=coach-latest-ema; new="$models/new"
mkdir -p "$new"
if ! curl -fsL --max-time 20 -o "$new/source.json" https://raw.githubusercontent.com/jkomiyama/sts2_coaching/main/model_source.json; then
    echo 'GitHub did not answer: the links in this folder are used' >&2
    cp "$ROOT/model_source.json" "$new/source.json"
fi
info_url="$(json "$new/source.json" info)"; model_url="$(json "$new/source.json" model)"
get_info() { curl -fsSL --retry 3 -o "$new/$name.json" "$info_url" || die "could not download $info_url"; }

get_info
updates="$(json "$new/$name.json" updates)"
if [ -f "$models/$name.pt" ] && [ -f "$models/$name.json" ] && [ "$(json "$models/$name.json" updates)" = "$updates" ] \
    && [ "$(stat -f %z "$models/$name.pt")" = "$(json "$models/$name.json" bytes)" ]; then
    rm -rf "${models:?}/new"; echo "already the newest: update $updates"; exit 0
fi
for try in 1 2 3; do
    bytes="$(json "$new/$name.json" bytes)"
    [ "$(df -k "$models" | awk 'NR == 2 { print $4 }')" -gt $((bytes / 1024 + 200000)) ] || die "not enough free space for the model ($((bytes / 1000000)) MB)"
    echo "fetching update $updates, $((bytes / 1000000)) MB ..."
    curl -fL --retry 3 -o "$new/$name.pt" "$model_url" || die 'the download of the model failed; the old model, if any, stays'
    get_info   # (a newer one may have been written meanwhile)
    if [ "$(json "$new/$name.json" updates)" = "$updates" ] && [ "$(stat -f %z "$new/$name.pt")" = "$bytes" ]; then break; fi
    [ "$try" -lt 3 ] || die 'the file was incomplete or changed on every try; the old model, if any, stays'
    updates="$(json "$new/$name.json" updates)"
done
echo 'checking it ...'
"$PYTHON" -c 'import sys; sys.path.insert(0, sys.argv[1]); from coach_engine import Coach; print(Coach(sys.argv[2], "cpu").hello())' "$RUNTIME/server" "$new/$name.pt" \
    || die "this model does not fit the coach's code (the network has probably changed): download the newest release of the coach. The old model, if any, stays; the new file is in $new"
mv -f "$new/$name.pt" "$models/$name.pt"; mv -f "$new/$name.json" "$models/$name.json"
rm -rf "${models:?}/new"
echo "the coach uses update $updates from the next start of the game"
