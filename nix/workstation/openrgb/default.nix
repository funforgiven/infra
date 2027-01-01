_:
let
  # Temporary override until OpenRGB merges MR !4007 (MS-7E49 Dragon / IO Shield
  # + Carbon M.2 zones) plus the MAX WIFI DMI alias and nixpkgs ships that release.
  mkOpenrgb =
    pkgs:
    pkgs.openrgb.overrideAttrs (
      _: prev: {
        version = "1.1-unstable-2026-12-31";
        src = pkgs.fetchFromGitLab {
          owner = "CalcProgrammer1";
          repo = "OpenRGB";
          rev = "a162efbd79b7cf56871ff06a8508844921ed0bf5";
          hash = "sha256-4HUQlRxrfRwRcZQcF1aGQ0fqYtf8r3lGgXnyyf4Wevk=";
        };
        patches = (prev.patches or [ ]) ++ [
          (pkgs.fetchurl {
            url = "https://gitlab.com/CalcProgrammer1/OpenRGB/-/commit/31bdf7a5a2bc027208d4e843c145208bb2b4cd51.diff";
            hash = "sha256-eLbMPLRDbc8ZgtUwyYRIVnW+Shg/bYVtUGGxLAmtYdQ=";
          })
          ./msi-x870e-carbon-max.patch
        ];
        postPatch = (prev.postPatch or "") + ''
          # Upstream RetroidAYNControllerDetect_Linux.cpp double-escapes quotes in its custom udev rule.
          substituteInPlace Controllers/RetroidAYNController/RetroidAYNControllerDetect_Linux.cpp \
            --replace-fail '\\\"' '\"'
        '';
        meta = (prev.meta or { }) // {
          changelog = "https://gitlab.com/CalcProgrammer1/OpenRGB/-/commits/a162efbd79b7cf56871ff06a8508844921ed0bf5";
        };
      }
    );
in
{
  nixos.modules.openrgb =
    { pkgs, ... }:
    {
      services.hardware.openrgb = {
        enable = true;
        package = mkOpenrgb pkgs;
        server = {
          host = "127.0.0.1";
          port = 6742;
        };
      };
    };

  home.gui =
    {
      config,
      lib,
      pkgs,
      ...
    }:
    let
      openrgbPackage = mkOpenrgb pkgs;
      syncSource = lib.fileset.toSource {
        root = ./.;
        fileset = ./sync.py;
      };
      syncTool = pkgs.writeShellApplication {
        name = "openrgb-dms-sync";
        runtimeInputs = [
          openrgbPackage
          pkgs.python3
        ];
        text = ''
          export PYTHONDONTWRITEBYTECODE=1
          exec python3 ${syncSource}/sync.py "$@"
        '';
      };
      paletteTemplate = pkgs.writeText "openrgb-palette.json" (
        builtins.toJSON {
          source_color = "{{colors.source_color.dark.hex}}";
          primary = "{{colors.primary.dark.hex}}";
        }
      );
      paletteOutput = "${config.xdg.cacheHome}/dms/openrgb-palette.json";
    in
    {
      home.packages = [ syncTool ];

      # DMS merges drop-in configs from ~/.config/matugen/dms/configs/*.toml on
      # startup, wallpaper changes, and theme mode switches.
      xdg.configFile."matugen/dms/configs/openrgb.toml".text = ''
        [templates.openrgb]
        input_path = '${paletteTemplate}'
        output_path = '${paletteOutput}'
        post_hook = 'sh -c "command -v openrgb >/dev/null 2>&1 && ${lib.getExe syncTool} --palette ${paletteOutput} >/dev/null 2>&1 &"'
      '';

      # Re-sync automatically on `nixos-rebuild switch` via sd-switch when
      # OpenRGB or openrgb-dms-sync changes, without restarting DMS.
      systemd.user.services.openrgb-dms-sync = {
        Unit = {
          Description = "Sync DMS theme palette to OpenRGB";
          After = [ "graphical-session.target" ];
          PartOf = [ "graphical-session.target" ];
          ConditionPathExists = "/run/current-system/sw/bin/openrgb";
          StartLimitBurst = 3;
          X-Restart-Triggers = [
            "${openrgbPackage}"
            "${syncTool}"
            "${config.xdg.configFile."matugen/dms/configs/openrgb.toml".source}"
          ];
        };

        Service = {
          Type = "simple";
          RemainAfterExit = true;
          ExecStart = "${lib.getExe syncTool} --palette ${paletteOutput}";
          Restart = "on-failure";
          RestartSec = 2;
        };

        Install = {
          WantedBy = [ "graphical-session.target" ];
        };
      };
    };
}
