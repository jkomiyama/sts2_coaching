#!/bin/bash
# Fetches a newer model, if there is one:  bash update.sh   (a newer version of the mod itself: run install.sh of its release)
exec bash "$(dirname "${BASH_SOURCE[0]}")/scripts/macos/fetch_model.sh"
