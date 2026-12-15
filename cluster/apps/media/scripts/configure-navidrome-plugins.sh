#!/bin/sh
set -eu
umask 077

# Fail before opening the database if the projected packages disagree with the pin.
(cd "$ND_PLUGINS_FOLDER" && sha256sum -c /config/plugins.sha256)

navidrome=/app/navidrome
"$navidrome" plugin validate /plugins/audiomuseai.ndp
"$navidrome" plugin validate /plugins/nd-lyrics.ndp
"$navidrome" plugin rescan
"$navidrome" plugin edit audiomuseai \
  --config-file "/config/audiomuseai.json" \
  --all-users --all-libraries --no-write-access
"$navidrome" plugin edit nd-lyrics \
  --config-file "/config/nd-lyrics.json" \
  --all-users --all-libraries --no-write-access
"$navidrome" plugin enable audiomuseai
"$navidrome" plugin enable nd-lyrics
