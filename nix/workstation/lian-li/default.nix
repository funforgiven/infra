{ inputs, ... }:
{
  nixos.modules.lian-li = {
    imports = [ inputs.lian-li-linux.nixosModules.default ];

    services.lian-li-linux = {
      enable = true;
      systemService.enable = true;
      evdi.enable = false;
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
        name = "lianli-dms-sync";
        runtimeInputs = [ pkgs.python3 ];
        text = ''
          export PYTHONDONTWRITEBYTECODE=1
          exec python3 ${syncSource}/sync.py "$@"
        '';
      };
      paletteTemplate = pkgs.writeText "lianli-palette.json" (
        builtins.toJSON {
          surface = "{{colors.surface.dark.hex}}";
          surface_container = "{{colors.surface_container.dark.hex}}";
          surface_container_high = "{{colors.surface_container_high.dark.hex}}";
          primary = "{{colors.primary.dark.hex}}";
          secondary = "{{colors.secondary.dark.hex}}";
          tertiary = "{{colors.tertiary.dark.hex}}";
          on_surface = "{{colors.on_surface.dark.hex}}";
          on_surface_variant = "{{colors.on_surface_variant.dark.hex}}";
          outline = "{{colors.outline.dark.hex}}";
          error = "{{colors.error.dark.hex}}";
        }
      );
      paletteOutput = "${config.xdg.cacheHome}/dms/lianli-palette.json";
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
    };
}
