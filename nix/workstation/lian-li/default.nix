{ inputs, ... }:
{
  nixos.modules.lian-li =
    { config, lib, ... }:
    {
      imports = [ inputs.lian-li-linux.nixosModules.default ];

      options.services.lian-li-linux.dmsSync = {
        lcdOrientation = lib.mkOption {
          type = lib.types.enum [
            0
            90
            180
            270
          ];
          default = 0;
          description = "Clockwise rotation in degrees applied to the HydroShift LCD telemetry canvas.";
        };

        lcdBrightness = lib.mkOption {
          type = lib.types.ints.between 0 100;
          default = 75;
          description = "HydroShift LCD backlight brightness percentage.";
        };
      };

      config = {
        services.lian-li-linux = {
          enable = true;
          systemService.enable = true;
          evdi.enable = false;
        };

        environment.etc."lianli-dms-sync.json".text = builtins.toJSON {
          lcd_orientation = config.services.lian-li-linux.dmsSync.lcdOrientation;
          lcd_brightness = config.services.lian-li-linux.dmsSync.lcdBrightness;
        };
      };
    };

  home.gui =
    {
      config,
      lib,
      osConfig ? null,
      pkgs,
      ...
    }:
    let
      syncSource = lib.fileset.toSource {
        root = ./.;
        fileset = ./sync.py;
      };
      syncTool = pkgs.writeShellApplication {
        name = "lianli-dms-sync";
        runtimeInputs = [ pkgs.python3 ];
        text = ''
          export PYTHONDONTWRITEBYTECODE=1
          exec python3 ${syncSource}/sync.py \
            --font-bold ${pkgs.rubik}/share/fonts/opentype/Rubik-Bold.otf \
            --font-medium ${pkgs.rubik}/share/fonts/opentype/Rubik-SemiBold.otf \
            --font-mono ${pkgs.jetbrains-mono}/share/fonts/opentype/JetBrainsMono-Bold.otf \
            "$@"
        '';
      };
      paletteTemplate = pkgs.writeText "lianli-palette.json" (
        builtins.toJSON {
          source_color = "{{colors.source_color.dark.hex}}";
          surface = "{{colors.surface.dark.hex}}";
          surface_container = "{{colors.surface_container.dark.hex}}";
          surface_container_high = "{{colors.surface_container_high.dark.hex}}";
          surface_container_highest = "{{colors.surface_container_highest.dark.hex}}";
          primary = "{{colors.primary.dark.hex}}";
          primary_container = "{{colors.primary_container.dark.hex}}";
          on_primary_container = "{{colors.on_primary_container.dark.hex}}";
          secondary = "{{colors.secondary.dark.hex}}";
          tertiary = "{{colors.tertiary.dark.hex}}";
          tertiary_container = "{{colors.tertiary_container.dark.hex}}";
          on_tertiary_container = "{{colors.on_tertiary_container.dark.hex}}";
          on_surface = "{{colors.on_surface.dark.hex}}";
          on_surface_variant = "{{colors.on_surface_variant.dark.hex}}";
          outline_variant = "{{colors.outline_variant.dark.hex}}";
          error = "{{colors.error.dark.hex}}";
        }
      );
      paletteOutput = "${config.xdg.cacheHome}/dms/lianli-palette.json";
      hostSyncHash = lib.optionals (osConfig != null && osConfig.services ? lian-li-linux) [
        (builtins.hashString "sha256" (builtins.toJSON osConfig.services.lian-li-linux.dmsSync))
      ];
    in
    {
      home.packages = [ syncTool ];

      # DMS automatically merges drop-in configs from ~/.config/matugen/dms/configs/*.toml
      # on startup, wallpaper changes, and theme mode switches.
      xdg.configFile."matugen/dms/configs/lianli.toml".text = ''
        [templates.lianli]
        input_path = '${paletteTemplate}'
        output_path = '${paletteOutput}'
        post_hook = 'sh -c "command -v lianli-daemon >/dev/null 2>&1 && ${lib.getExe syncTool} --palette ${paletteOutput} >/dev/null 2>&1 &"'
      '';

      # Re-sync automatically on `nixos-rebuild switch` via sd-switch when
      # lianli-dms-sync or host LCD settings change, without restarting DMS.
      systemd.user.services.lianli-dms-sync = {
        Unit = {
          Description = "Sync DMS theme palette to lianli-daemon";
          After = [ "graphical-session.target" ];
          PartOf = [ "graphical-session.target" ];
          ConditionPathExists = "/run/current-system/sw/bin/lianli-daemon";
          StartLimitBurst = 3;
          X-Restart-Triggers = [
            "${syncTool}"
            "${config.xdg.configFile."matugen/dms/configs/lianli.toml".source}"
          ]
          ++ hostSyncHash;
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
