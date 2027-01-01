_: {
  home.gui =
    {
      config,
      lib,
      pkgs,
      ...
    }:
    let
      spawn = command: { spawn = command; };
      niriAction = action: { ${action} = { }; };
      niriActionWith = action: argument: { ${action} = argument; };
      mapActions = lib.mapAttrs (_: niriAction);
      dms = lib.getExe config.programs.dank-material-shell.package;
      dfiles = lib.getExe config.programs.dux-files.package;
      uwsm = lib.getExe pkgs.uwsm;
      uwsmApp = lib.getExe' pkgs.uwsm "uwsm-app";
      launch =
        command:
        spawn (
          [
            uwsmApp
            "-t"
            "service"
            "-s"
            "a"
            "-p"
            "KillMode=mixed"
            "--"
          ]
          ++ command
        );
      dmsIpc =
        args:
        spawn (
          [
            dms
            "ipc"
            "call"
          ]
          ++ args
        );
      dmsScreenshot =
        args:
        spawn (
          [
            dms
            "screenshot"
          ]
          ++ args
        );
      dmsColorPick = [
        dms
        "color"
        "pick"
        "-a"
      ];
      logoutCommand = [
        uwsm
        "stop"
      ];

      workspaceNumbers = lib.range 1 9;
      focusWorkspaceBinds = lib.listToAttrs (
        map (index: {
          name = "Mod+${toString index}";
          value = niriActionWith "focus-workspace" index;
        }) workspaceNumbers
      );
      moveWorkspaceBinds = lib.listToAttrs (
        map (index: {
          name = "Mod+Shift+${toString index}";
          value = niriActionWith "move-column-to-workspace" index;
        }) workspaceNumbers
      );
      alternateMoveWorkspaceBinds = lib.listToAttrs (
        map (index: {
          name = "Mod+Ctrl+${toString index}";
          value = niriActionWith "move-column-to-workspace" index;
        }) workspaceNumbers
      );
    in
    {
      wayland.windowManager.niri.settings = {
        binds = {
          "Super".release.toggle-overview = { };
          "Mod+D" = (niriAction "toggle-overview") // {
            _props.repeat = false;
          };
          "Mod+Tab" = (niriAction "toggle-overview") // {
            _props.repeat = false;
          };
          "Mod+Shift+Slash" = niriAction "show-hotkey-overlay";

          "Mod+E" = launch [ dfiles ];
          "Mod+T" = launch [ (lib.getExe pkgs.foot) ];
          "Mod+Return" = launch [ (lib.getExe pkgs.foot) ];
          "Mod+Space" =
            (dmsIpc [
              "spotlight"
              "toggle"
            ])
            // {
              _props.repeat = false;
            };
          "Mod+M" =
            (dmsIpc [
              "processlist"
              "toggle"
            ])
            // {
              _props.repeat = false;
            };
          "Mod+X" =
            (dmsIpc [
              "powermenu"
              "toggle"
            ])
            // {
              _props.repeat = false;
            };
          "Super+Alt+L" =
            (dmsIpc [
              "lock"
              "lock"
            ])
            // {
              _props.repeat = false;
            };
          "Mod+Shift+C" = (spawn dmsColorPick) // {
            _props.repeat = false;
          };
          "Mod+Shift+E" = (spawn logoutCommand) // {
            _props.repeat = false;
          };

          "Mod+Q" = (niriAction "close-window") // {
            _props.repeat = false;
          };
          "Mod+F" = niriAction "maximize-column";
          "Mod+Shift+F" = niriAction "fullscreen-window";
          "Mod+Ctrl+Shift+F" = niriAction "toggle-windowed-fullscreen";
          "Mod+Shift+T" = niriAction "toggle-window-floating";
          "Mod+Shift+V" = niriAction "switch-focus-between-floating-and-tiling";
          "Mod+W" = niriAction "toggle-column-tabbed-display";

          "Mod+Home" = niriAction "focus-column-first";
          "Mod+End" = niriAction "focus-column-last";
          "Mod+Ctrl+Home" = niriAction "move-column-to-first";
          "Mod+Ctrl+End" = niriAction "move-column-to-last";

          "Mod+Page_Down" = niriAction "focus-workspace-down";
          "Mod+Page_Up" = niriAction "focus-workspace-up";
          "Mod+U" = niriAction "focus-workspace-down";
          "Mod+I" = niriAction "focus-workspace-up";
          "Mod+Ctrl+Down" = niriAction "move-column-to-workspace-down";
          "Mod+Ctrl+Up" = niriAction "move-column-to-workspace-up";
          "Mod+Ctrl+U" = niriAction "move-column-to-workspace-down";
          "Mod+Ctrl+I" = niriAction "move-column-to-workspace-up";
          "Mod+Ctrl+Shift+U" = niriAction "move-column-to-new-workspace-below";
          "Mod+Ctrl+Shift+I" = niriAction "move-column-to-new-workspace-above";
          "Mod+Ctrl+Shift+Page_Down" = niriAction "move-column-to-new-workspace-below";
          "Mod+Ctrl+Shift+Page_Up" = niriAction "move-column-to-new-workspace-above";
          "Mod+Shift+Page_Down" = niriAction "move-workspace-down";
          "Mod+Shift+Page_Up" = niriAction "move-workspace-up";
          "Mod+Shift+U" = niriAction "move-workspace-down";
          "Mod+Shift+I" = niriAction "move-workspace-up";

          "Mod+WheelScrollDown" = niriAction "focus-column-right";
          "Mod+WheelScrollUp" = niriAction "focus-column-left";
          "Mod+Ctrl+WheelScrollDown" = niriAction "move-column-right";
          "Mod+Ctrl+WheelScrollUp" = niriAction "move-column-left";
          "Mod+WheelScrollRight" = niriAction "focus-column-right";
          "Mod+WheelScrollLeft" = niriAction "focus-column-left";
          "Mod+Ctrl+WheelScrollRight" = niriAction "move-column-right";
          "Mod+Ctrl+WheelScrollLeft" = niriAction "move-column-left";
          "Mod+Shift+WheelScrollDown" = (niriAction "focus-workspace-down") // {
            _props.cooldown-ms = 150;
          };
          "Mod+Shift+WheelScrollUp" = (niriAction "focus-workspace-up") // {
            _props.cooldown-ms = 150;
          };
          "Mod+Ctrl+Shift+WheelScrollDown" = (niriAction "move-column-to-workspace-down") // {
            _props.cooldown-ms = 150;
          };
          "Mod+Ctrl+Shift+WheelScrollUp" = (niriAction "move-column-to-workspace-up") // {
            _props.cooldown-ms = 150;
          };

          "Mod+BracketLeft" = niriAction "consume-or-expel-window-left";
          "Mod+BracketRight" = niriAction "consume-or-expel-window-right";
          "Mod+Period" = niriAction "expel-window-from-column";

          "Mod+R" = niriAction "switch-preset-column-width";
          "Mod+Shift+R" = niriAction "switch-preset-window-height";
          "Mod+Ctrl+R" = niriAction "reset-window-height";
          "Mod+Ctrl+F" = niriAction "expand-column-to-available-width";
          "Mod+C" = niriAction "center-column";
          "Mod+Ctrl+C" = niriAction "center-visible-columns";
          "Mod+Minus" = niriActionWith "set-column-width" "-10%";
          "Mod+Equal" = niriActionWith "set-column-width" "+10%";
          "Mod+Shift+Minus" = niriActionWith "set-window-height" "-10%";
          "Mod+Shift+Equal" = niriActionWith "set-window-height" "+10%";

          "XF86Launch1" = (dmsScreenshot [ "region" ]) // {
            _props.repeat = false;
          };
          "Ctrl+XF86Launch1" = (dmsScreenshot [ "full" ]) // {
            _props.repeat = false;
          };
          "Alt+XF86Launch1" = (dmsScreenshot [ "window" ]) // {
            _props.repeat = false;
          };
          "Shift+XF86Launch1" = (dmsScreenshot [ "draw" ]) // {
            _props.repeat = false;
          };
          "Mod+Shift+XF86Launch1" = (dmsScreenshot [ "scroll" ]) // {
            _props.repeat = false;
          };
          "Print" = (dmsScreenshot [ "region" ]) // {
            _props.repeat = false;
          };
          "Ctrl+Print" = (dmsScreenshot [ "full" ]) // {
            _props.repeat = false;
          };
          "Alt+Print" = (dmsScreenshot [ "window" ]) // {
            _props.repeat = false;
          };
          "Shift+Print" = (dmsScreenshot [ "draw" ]) // {
            _props.repeat = false;
          };
          "Mod+Shift+Print" = (dmsScreenshot [ "scroll" ]) // {
            _props.repeat = false;
          };

          "Mod+Escape" = (niriAction "toggle-keyboard-shortcuts-inhibit") // {
            _props.allow-inhibiting = false;
          };
        }
        // mapActions {
          "Mod+Left" = "focus-column-left";
          "Mod+Down" = "focus-window-down";
          "Mod+Up" = "focus-window-up";
          "Mod+Right" = "focus-column-right";
          "Mod+H" = "focus-column-left";
          "Mod+J" = "focus-window-down";
          "Mod+K" = "focus-window-up";
          "Mod+L" = "focus-column-right";

          "Mod+Shift+Left" = "move-column-left";
          "Mod+Shift+Down" = "move-window-down";
          "Mod+Shift+Up" = "move-window-up";
          "Mod+Shift+Right" = "move-column-right";
          "Mod+Shift+H" = "move-column-left";
          "Mod+Shift+J" = "move-window-down";
          "Mod+Shift+K" = "move-window-up";
          "Mod+Shift+L" = "move-column-right";

          "Mod+Ctrl+Left" = "focus-monitor-left";
          "Mod+Ctrl+Right" = "focus-monitor-right";
          "Mod+Ctrl+H" = "focus-monitor-left";
          "Mod+Ctrl+J" = "focus-monitor-down";
          "Mod+Ctrl+K" = "focus-monitor-up";
          "Mod+Ctrl+L" = "focus-monitor-right";

          "Mod+Ctrl+Shift+Left" = "move-column-to-monitor-left";
          "Mod+Ctrl+Shift+Down" = "move-column-to-monitor-down";
          "Mod+Ctrl+Shift+Up" = "move-column-to-monitor-up";
          "Mod+Ctrl+Shift+Right" = "move-column-to-monitor-right";
          "Mod+Ctrl+Shift+H" = "move-column-to-monitor-left";
          "Mod+Ctrl+Shift+J" = "move-column-to-monitor-down";
          "Mod+Ctrl+Shift+K" = "move-column-to-monitor-up";
          "Mod+Ctrl+Shift+L" = "move-column-to-monitor-right";
        }
        // focusWorkspaceBinds
        // moveWorkspaceBinds
        // alternateMoveWorkspaceBinds;

        recent-windows.binds = {
          "Alt+Tab".next-window._props.scope = "output";
          "Alt+Shift+Tab".previous-window._props.scope = "output";
          "Alt+grave".next-window._props = {
            filter = "app-id";
            scope = "output";
          };
          "Alt+Shift+grave".previous-window._props = {
            filter = "app-id";
            scope = "output";
          };
          "Mod+Tab".next-window._props.scope = "output";
          "Mod+Shift+Tab".previous-window._props.scope = "output";
          "Mod+grave".next-window._props = {
            filter = "app-id";
            scope = "output";
          };
          "Mod+Shift+grave".previous-window._props = {
            filter = "app-id";
            scope = "output";
          };
        };
      };
    };
}
