{ config, ... }:
let
  quickshellConfigName = config.dendritic.quickshell.configName;
in
{
  home.gui =
    {
      config,
      lib,
      pkgs,
      ...
    }:
    let
      spawn = command: { action.spawn = command; };
      niriAction = action: { action.${action} = [ ]; };
      niriActionWith = action: argument: { action.${action} = argument; };
      mapActions = lib.mapAttrs (_: niriAction);
      quickshell = lib.getExe' config.programs.quickshell.package "qs";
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
      launcherCommand = [
        quickshell
        "-c"
        quickshellConfigName
        "ipc"
        "call"
        "launcher"
        "toggle"
      ];
      clipboardCommand = [
        quickshell
        "-c"
        quickshellConfigName
        "ipc"
        "call"
        "clipboard"
        "toggle"
      ];
      pickColor = pkgs.writeShellApplication {
        name = "niri-pick-color";
        runtimeInputs = [
          config.programs.niri.package
          pkgs.gnused
          pkgs.wl-clipboard
        ];
        text = ''
          hex="$(niri msg pick-color | sed -n 's/^Hex: //p')"
          if [[ -n "$hex" ]]; then
            printf '%s' "$hex" | wl-copy
          fi
        '';
      };
      screenshotAnnotate = pkgs.writeShellApplication {
        name = "niri-screenshot-annotate";
        runtimeInputs = [
          config.programs.niri.package
          pkgs.coreutils
          pkgs.satty
          pkgs.wl-clipboard
        ];
        text = ''
          runtime_dir="''${XDG_RUNTIME_DIR:-/tmp}"
          tmp_dir="$(mktemp -d "$runtime_dir/niri-satty.XXXXXX")"
          trap 'rm -rf "$tmp_dir"' EXIT
          capture="$tmp_dir/capture.png"

          niri msg action screenshot --path "$capture"

          previous_size=0
          stable_ticks=0
          for _ in $(seq 1 1200); do
            if [[ -s "$capture" ]]; then
              current_size="$(stat -c '%s' "$capture" 2>/dev/null || echo 0)"
              if (( current_size > 0 && current_size == previous_size )); then
                stable_ticks=$((stable_ticks + 1))
                if (( stable_ticks >= 2 )); then
                  break
                fi
              else
                previous_size="$current_size"
                stable_ticks=0
              fi
            fi
            sleep 0.1
          done

          if [[ ! -s "$capture" ]]; then
            exit 0
          fi

          mkdir -p "${config.xdg.userDirs.pictures}/Screenshots"
          satty \
            --filename "$capture" \
            --output-filename "${config.xdg.userDirs.pictures}/Screenshots/Screenshot from %Y-%m-%d %H-%M-%S.png" \
            --copy-command wl-copy \
            --disable-notifications \
            --font-family "${config.stylix.fonts.sansSerif.name}"
        '';
      };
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
      programs.niri.settings.binds = {
        "Mod+D" = (niriAction "toggle-overview") // {
          repeat = false;
        };
        "Mod+Tab" = (niriAction "toggle-overview") // {
          repeat = false;
        };
        "Mod+Shift+Slash" = niriAction "show-hotkey-overlay";

        "Mod+E" = launch [ (lib.getExe pkgs.kdePackages.dolphin) ];
        "Mod+T" = launch [ (lib.getExe pkgs.foot) ];
        "Mod+Return" = launch [ (lib.getExe pkgs.foot) ];
        "Mod+V" = (spawn clipboardCommand) // {
          repeat = false;
        };
        "Mod+Shift+C" = (spawn [ (lib.getExe pickColor) ]) // {
          repeat = false;
        };
        "Mod+Shift+E" = (spawn logoutCommand) // {
          repeat = false;
        };

        "Mod+Q" = (niriAction "close-window") // {
          repeat = false;
        };
        "Mod+F" = niriAction "maximize-column";
        "Mod+Shift+F" = niriAction "fullscreen-window";
        "Mod+Ctrl+Shift+F" = niriAction "toggle-windowed-fullscreen";
        "Mod+Shift+T" = niriAction "toggle-window-floating";
        "Mod+Shift+V" = niriAction "switch-focus-between-floating-and-tiling";
        "Mod+W" = niriAction "toggle-column-tabbed-display";

        "Mod+Space" = (spawn launcherCommand) // {
          repeat = false;
        };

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
          cooldown-ms = 150;
        };
        "Mod+Shift+WheelScrollUp" = (niriAction "focus-workspace-up") // {
          cooldown-ms = 150;
        };
        "Mod+Ctrl+Shift+WheelScrollDown" = (niriAction "move-column-to-workspace-down") // {
          cooldown-ms = 150;
        };
        "Mod+Ctrl+Shift+WheelScrollUp" = (niriAction "move-column-to-workspace-up") // {
          cooldown-ms = 150;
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

        "XF86Launch1" = niriAction "screenshot";
        "Ctrl+XF86Launch1" = niriAction "screenshot-screen";
        "Alt+XF86Launch1" = niriAction "screenshot-window";
        "Shift+XF86Launch1" = (spawn [ (lib.getExe screenshotAnnotate) ]) // {
          repeat = false;
        };
        "Print" = niriAction "screenshot";
        "Ctrl+Print" = niriAction "screenshot-screen";
        "Alt+Print" = niriAction "screenshot-window";
        "Shift+Print" = (spawn [ (lib.getExe screenshotAnnotate) ]) // {
          repeat = false;
        };
        "Mod+Escape" = (niriAction "toggle-keyboard-shortcuts-inhibit") // {
          allow-inhibiting = false;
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
    };
}
