_: {
  home.gui =
    {
      config,
      lib,
      pkgs,
      ...
    }:
    let
      clipboardController = pkgs.writeShellApplication {
        name = "funforgiven-clipboardctl";
        runtimeEnv = {
          CLIPHIST_BIN = lib.getExe pkgs.cliphist;
          NIRI_BIN = lib.getExe config.programs.niri.package;
          WL_COPY_BIN = lib.getExe' pkgs.wl-clipboard "wl-copy";
          WL_PASTE_BIN = lib.getExe' pkgs.wl-clipboard "wl-paste";
        };
        text = ''
          exec ${lib.getExe pkgs.python3} ${./clipboard/controller.py} "$@"
        '';
      };

      watcherService =
        {
          description,
          mimeType,
        }:
        {
          Unit = {
            Description = description;
            PartOf = [ "graphical-session.target" ];
            Requisite = [ "graphical-session.target" ];
            ConditionEnvironment = [ "WAYLAND_DISPLAY" ];
            After = [ "graphical-session.target" ];
          };
          Service = {
            ExecStart = lib.escapeShellArgs [
              (lib.getExe' pkgs.wl-clipboard "wl-paste")
              "--type"
              mimeType
              "--watch"
              (lib.getExe clipboardController)
              "store"
            ];
            PassEnvironment = [
              "WAYLAND_DISPLAY"
              "NIRI_SOCKET"
              "XDG_RUNTIME_DIR"
            ];
            Restart = "on-failure";
            RestartSec = 2;
            Slice = "background-graphical.slice";
          };
          Install.WantedBy = [ "graphical-session.target" ];
        };
    in
    {
      options.dendritic.clipboardControllerPackage = lib.mkOption {
        type = lib.types.package;
        readOnly = true;
        internal = true;
        description = "Helper package used by Quickshell and cliphist watchers.";
      };

      config = {
        dendritic.clipboardControllerPackage = clipboardController;

        home.packages = [
          pkgs.cliphist
          clipboardController
        ];

        systemd.user.services = {
          cliphist-watch-text = watcherService {
            description = "Record Wayland text clipboard history";
            mimeType = "text";
          };
          cliphist-watch-image = watcherService {
            description = "Record Wayland image clipboard history";
            mimeType = "image";
          };
        };
      };
    };
}
