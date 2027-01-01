_: {
  nixos.modules.openrgb = {
    services.hardware.openrgb = {
      enable = true;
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
      syncSource = lib.fileset.toSource {
        root = ./.;
        fileset = ./sync.py;
      };
      syncTool = pkgs.writeShellApplication {
        name = "openrgb-dms-sync";
        runtimeInputs = [
          pkgs.openrgb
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
    };
}
