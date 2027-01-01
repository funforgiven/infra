{ config, lib, ... }:
{
  perSystem =
    { pkgs, system, ... }:
    let
      pluginsDir = ./plugins;
    in
    {
      checks =
        lib.mkIf (system == config.dendritic.hosts.${config.dendritic.workstationCheckHost}.system)
          {
            dms-plugins =
              pkgs.runCommandLocal "dms-plugins-check"
                {
                  nativeBuildInputs = [
                    pkgs.jq
                    pkgs.nodejs
                  ];
                }
                ''
                  set -euo pipefail
                  for manifest in ${pluginsDir}/*/plugin.json; do
                    jq -e '
                      (.id | type == "string" and length > 0)
                      and (.name | type == "string" and length > 0)
                      and (.type | type == "string" and length > 0)
                      and (
                        (.component | type == "string" and length > 0)
                        or (.components | type == "object" and (keys | length > 0))
                      )
                      and (.capabilities | type == "array" and length > 0)
                    ' "$manifest" >/dev/null

                    plugin_dir="$(dirname "$manifest")"
                    while IFS= read -r component; do
                      test -f "$plugin_dir/$component"
                    done < <(jq -r 'if .components then .components[] else .component end' "$manifest")
                  done

                  # Guard against shadowing PluginComponent's built-in bar-forwarded properties.
                  if grep -rnE '^\s*property\s+\w+\s+(section|barThickness|widgetThickness|barSpacing|barConfig|axis|parentScreen|pluginId|pluginService)\b' ${pluginsDir}/*/*Widget.qml; then
                    echo "Widget QML must not shadow PluginComponent bar properties" >&2
                    exit 1
                  fi

                  node -e '
                    const fs = require("fs");
                    const vm = require("vm");
                    const src = fs.readFileSync("${pluginsDir}/audio-router/AudioModel.js", "utf8")
                      .replace(/^\.pragma library\s*/m, "");
                    const ctx = {};
                    vm.runInNewContext(src + "\nthis.__api = { buildSnapshot, isPlaybackStream };", ctx);
                    const { buildSnapshot } = ctx.__api;
                    const defs = [
                      { id: "system", label: "System", sinkName: "funforgiven.audio.channel.system" },
                      { id: "voice", label: "Voice Chat", sinkName: "funforgiven.audio.channel.voice" },
                      { id: "music", label: "Music", sinkName: "funforgiven.audio.channel.music" }
                    ];
                    const nodes = [
                      { id: 1, name: "funforgiven.audio.channel.system", properties: { "funforgiven.audio.channel": "system", "funforgiven.audio.kind": "sink" } },
                      { id: 2, name: "funforgiven.audio.channel.voice", properties: { "funforgiven.audio.channel": "voice", "funforgiven.audio.kind": "sink" } },
                      { id: 3, name: "funforgiven.audio.channel.music", properties: { "funforgiven.audio.channel": "music", "funforgiven.audio.kind": "sink" } },
                      { id: 20, name: "Firefox", isStream: true, type: 8, ready: true, properties: { "media.class": "Stream/Output/Audio", "application.name": "Firefox", "object.serial": "200" } }
                    ];
                    const links = [{ sourceId: 20, targetId: 3, usable: true }];
                    const snap = buildSnapshot(defs, nodes, links, 8);
                    if (snap.groups.length !== 1 || snap.groups[0].channelId !== "music") throw new Error("unexpected groups");
                  '
                  touch "$out"
                '';
          };
    };
}
