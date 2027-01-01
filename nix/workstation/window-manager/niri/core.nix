_: {
  nixos.modules.niri =
    { pkgs, ... }:
    {
      programs.niri = {
        enable = true;
        package = pkgs.niri;
        useNautilus = false;
      };

      programs.uwsm = {
        enable = true;
        waylandCompositors.niri = {
          prettyName = "Niri";
          comment = "Niri managed by UWSM";
          binPath = "/run/current-system/sw/bin/niri";
          # UWSM owns the process and target lifecycle. Niri still needs its
          # session mode to export compositor environment and provide its
          # org.freedesktop.ScreenSaver idle-inhibit bridge for portals.
          extraArgs = [ "--session" ];
        };
      };
    };

  home.gui =
    {
      lib,
      pkgs,
      ...
    }:
    {
      home.packages = [ pkgs.wl-clipboard ];

      wayland.windowManager.niri = {
        enable = true;
        package = pkgs.niri;
        # NixOS programs.niri + UWSM own session targets and portal plumbing.
        systemd.enable = false;
        portalPackage = null;
        xwaylandSatellitePackage = pkgs.xwayland-satellite;
        checkConfig = true;

        settings = {
          # UWSM owns the graphical-session targets, while Niri supplies the
          # compositor-created Wayland and IPC variables at readiness.
          _children = [
            {
              spawn-at-startup._args = [
                (lib.getExe pkgs.uwsm)
                "finalize"
              ];
            }
          ];

          prefer-no-csd = { };
          screenshot-path = "~/Pictures/Screenshots/Screenshot from %Y-%m-%d %H-%M-%S.png";

          cursor = {
            hide-when-typing = { };
            hide-after-inactive-ms = 30000;
          };

          gestures.hot-corners.off = { };

          xwayland-satellite.path = lib.getExe pkgs.xwayland-satellite;
        };

        extraConfig = lib.mkAfter ''
          layer-rule {
              match namespace="dms:blurwallpaper"
              place-within-backdrop true
          }

          layer-rule {
              match namespace="^dms:niri-overview-spotlight$"
              focus-on-type-in-overview true
          }

          include optional=true "dms/colors.kdl"
        '';
      };
    };
}
