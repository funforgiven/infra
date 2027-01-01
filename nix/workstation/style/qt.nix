_:
let
  qtEnvironment = {
    QT_AUTO_SCREEN_SCALE_FACTOR = "1";
    QT_QPA_PLATFORM = "wayland;xcb";
    QT_QPA_PLATFORMTHEME = "qtengine";
    QT_QPA_PLATFORMTHEME_QT6 = "qtengine";
    QT_WAYLAND_DISABLE_WINDOWDECORATION = "1";
  };
in
{
  nixos.modules.qt =
    { pkgs, ... }:
    {
      qt.enable = true;

      environment = {
        sessionVariables = qtEnvironment;
        systemPackages = [
          pkgs.qtengine
          pkgs.kdePackages.breeze
          pkgs.kdePackages.qqc2-desktop-style
        ];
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
      initialQtengineConfig = pkgs.writeText "qtengine-initial-config.json" (
        builtins.toJSON {
          theme = {
            style = "breeze";
            font = {
              family = "Rubik";
              size = 11;
              weight = -1;
            };
            fontFixed = {
              family = "JetBrains Mono";
              size = 11;
              weight = -1;
            };
          };
          misc = {
            singleClickActivate = false;
            menusHaveIcons = true;
            shortcutsForContextMenus = true;
          };
        }
      );
    in
    {
      home.packages = [
        pkgs.qtengine
        pkgs.kdePackages.breeze
        pkgs.kdePackages.qqc2-desktop-style
      ];

      wayland.windowManager.niri.settings.environment = qtEnvironment;
      systemd.user.sessionVariables = qtEnvironment;

      # Keep config.json writable so DMS can atomically merge theme.colorScheme
      # and theme.iconTheme via `dms matugen qtengine` and repaint running apps.
      home.activation.seedQtengineConfig = lib.hm.dag.entryAfter [ "writeBoundary" ] ''
        mkdir -p "${config.xdg.configHome}/qtengine"
        if [ ! -e "${config.xdg.configHome}/qtengine/config.json" ]; then
          install -m 0644 ${initialQtengineConfig} "${config.xdg.configHome}/qtengine/config.json"
        fi
      '';

      assertions = [
        {
          assertion = !(builtins.hasAttr "QT_STYLE_OVERRIDE" config.home.sessionVariables);
          message = "Home Manager must not export QT_STYLE_OVERRIDE.";
        }
        {
          assertion = !(builtins.hasAttr "QT_STYLE_OVERRIDE" config.systemd.user.sessionVariables);
          message = "The systemd user environment must not export QT_STYLE_OVERRIDE.";
        }
      ];
    };
}
