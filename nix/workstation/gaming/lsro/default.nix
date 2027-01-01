_: {
  home.gui =
    {
      config,
      lib,
      pkgs,
      ...
    }:
    let
      # phBot's Qt GUI imports this optional pen-input API at startup.
      wine = pkgs.wineWow64Packages.unstable.overrideAttrs {
        postPatch = ''
          substituteInPlace dlls/user32/user32.spec --replace-fail \
            '# @ stub SkipPointerFrameMessages' '@ stdcall SkipPointerFrameMessages(long)'
          cat >> dlls/user32/input.c <<'EOF'

          BOOL WINAPI SkipPointerFrameMessages( UINT32 pointer_id )
          {
              FIXME( "Pointer %u: frame skipping is unsupported.\n", pointer_id );
              SetLastError( ERROR_CALL_NOT_IMPLEMENTED );
              return FALSE;
          }
          EOF
        '';
      };
      vcRuntime = pkgs.fetchurl {
        name = "VC_redist.x86.exe";
        url = "https://download.visualstudio.microsoft.com/download/pr/78d061c5-9ef3-42ab-98ed-3309d1095dc4/7B0117E6E20E9E349029C000A8A2715A52CF37C15B6BB697B2908E8BC7066CDF/VC_redist.x86.exe";
        sha256 = "7b0117e6e20e9e349029c000a8a2715a52cf37c15b6bb697b2908e8bc7066cdf";
      };
      vcRuntime64 = pkgs.fetchurl {
        name = "VC_redist.x64.exe";
        url = "https://download.visualstudio.microsoft.com/download/pr/78d061c5-9ef3-42ab-98ed-3309d1095dc4/9C02C9ED120F671B900E6B9471D890E3B2414117A7E53F4AE2E855466FA2B7C9/VC_redist.x64.exe";
        sha256 = "9c02c9ed120f671b900e6b9471d890e3b2414117a7e53f4ae2e855466fa2b7c9";
      };
      scale = config.dendritic.niri.outputs.primary.scale or 1;
      gameWindow = {
        width = 1440;
        height = 844;
      };
      gameKeys = pkgs.writeText "legion-xbindkeys" ''
        "${lib.getExe paste}"
          Control + v
      '';
      gameDesktop = pkgs.writeShellScript "legion-desktop" ''
        WAYLAND_DISPLAY="$LSRO_HOST_WAYLAND_DISPLAY" \
          ${lib.getExe' pkgs.xbindkeys "xbindkeys"} -n -f ${gameKeys} &
        exec env -u WAYLAND_DISPLAY -u WAYLAND_SOCKET \
          "$WINE" explorer /desktop=Legion,2048x1200,x11 "$1"
      '';
      prefix = "${config.home.homeDirectory}/Games/lsro";
      programsDirectory = "${prefix}/drive_c/users/${config.home.username}/AppData/Local/Programs";
      displaySettings = pkgs.writeText "lsro-display.reg" ''
        REGEDIT4

        [HKEY_CURRENT_USER\Software\Wine\Drivers]
        "Graphics"="wayland,x11"

        [HKEY_CURRENT_USER\Software\Microsoft\Windows NT\CurrentVersion\AppCompatFlags\Layers]
        "sro_client.exe"="HIGHDPIAWARE"

        [HKEY_CURRENT_USER\Software\Wine\AppDefaults\sro_client.exe\X11 Driver]
        "UseXRandR"="N"

        [HKEY_CURRENT_USER\Control Panel\Desktop]
        "LogPixels"=dword:${lib.fixedWidthString 8 "0" (lib.toHexString (builtins.floor (96 * scale)))}
        "FontSmoothingType"=dword:00000002
      '';
      mkLauncher =
        name: selectExecutable:
        pkgs.writeShellApplication {
          inherit name;
          runtimeInputs = [
            pkgs.coreutils
            pkgs.findutils
            pkgs.gnugrep
            pkgs.winetricks
            pkgs.util-linux
            pkgs.zenity
            wine
          ];
          runtimeEnv = {
            WINE = "${wine}/bin/wine";
            WINESERVER = "${wine}/bin/wineserver";
          };
          text = ''
            export WINEPREFIX=${lib.escapeShellArg prefix}
            if [[ $# -gt 1 ]]; then
              echo 'Usage: ${name} [path-to-exe]' >&2
              exit 2
            fi
            if [[ ''${1:-} == --help ]]; then
              echo 'Usage: ${name} [path-to-exe]'
              exit 0
            fi
            exe=''${1:-}
            mkdir -p -- "$WINEPREFIX"
            ${selectExecutable}
            if [[ ! -f "$exe" ]]; then
              printf 'File not found: %s\n' "$exe" >&2
              exit 1
            fi
            exe=$(realpath -- "$exe")
            (
              flock -x 9
              if ! grep -Fxq vcrun2013 "$WINEPREFIX/winetricks.log" 2>/dev/null; then
                winetricks -q vcrun2013 9>&-
              fi
              for runtime in ${vcRuntime} ${vcRuntime64}; do
                marker="$WINEPREFIX/.''${runtime##*/}"
                if [[ ! -e "$marker" ]]; then
                  "$WINE" "$runtime" /install /quiet /norestart 9>&-
                  touch "$marker"
                fi
              done
              settings_marker="$WINEPREFIX/.${baseNameOf (toString displaySettings)}"
              if [[ ! -e "$settings_marker" ]]; then
                "$WINE" regedit /S ${displaySettings} 9>&-
                touch "$settings_marker"
              fi
            ) 9>"$WINEPREFIX/.runtime.lock"
            cd -- "$(dirname -- "$exe")"
            ${
              if name == "lsro" then
                ''
                  export SDL_VIDEODRIVER=wayland SDL_VIDEO_WAYLAND_WMCLASS=lsro
                  export LSRO_HOST_WAYLAND_DISPLAY="$WAYLAND_DISPLAY"
                  exec ${lib.getExe pkgs.gamescope} --backend sdl -w 2048 -h 1200 \
                    -W ${toString gameWindow.width} -H ${toString gameWindow.height} -- \
                    ${gameDesktop} "$(basename -- "$exe")"
                ''
              else
                ''
                  exec "$WINE" "./$(basename -- "$exe")" "''${args[@]}"
                ''
            }
          '';
        };

      lsro = mkLauncher "lsro" ''
        if [[ -z "$exe" ]]; then
          window=$( ${lib.getExe config.wayland.windowManager.niri.package} msg -j windows | \
            ${lib.getExe pkgs.jq} -er 'first(.[] | select(.app_id == "lsro") | .id)') || window=
          if [[ -n "$window" ]]; then
            exec ${lib.getExe config.wayland.windowManager.niri.package} msg action focus-window --id "$window"
          fi
        fi
        client="$WINEPREFIX/drive_c/Legion"
        saved="$WINEPREFIX/legion-launcher"
        if [[ -z "$exe" && -f "$saved" ]]; then
          exe=$saved
        fi
        if [[ -z "$exe" && -d "$client" ]]; then
          exe=$(find "$client" -type f -iname silkroad.exe -print -quit)
        fi
        if [[ -z "$exe" ]]; then
          exe=$(zenity --file-selection --title="Select the extracted Legion game launcher" \
            --filename="$HOME/Games/" --file-filter='Windows programs | *.exe *.EXE')
        fi
        if [[ -f "$exe" && "$exe" != "$saved" ]]; then
          ln -sfnT -- "$(realpath -- "$exe")" "$saved"
        fi
      '';

      mkPhBotLauncher =
        name: app: executable: files:
        mkLauncher name ''
          args=()
          programs=${lib.escapeShellArg programsDirectory}
          if [[ -z "$exe" && -d "$programs" ]]; then
            exe=$(find "$programs" -type f -iname '${executable}' -print -quit)
          fi
          if [[ -z "$exe" ]]; then
            exe=$(zenity --file-selection --title="Select the ${app} release ZIP or installer" \
              --filename="$HOME/Downloads/" --file-filter='phBot package | *.zip *.exe *.EXE')
          fi
          if [[ -f "$exe" && ''${exe,,} == *.zip ]]; then
            mkdir -p -- "$programs"
            staging=$(mktemp -d "$programs/.phbot.XXXXXXXX")
            trap 'rm -rf -- "$staging"' EXIT
            ${lib.getExe' pkgs.unzip "unzip"} -qj "$exe" ${lib.escapeShellArgs files} -d "$staging"
            mv -T -- "$staging" "$programs/${app}"
            trap - EXIT
            exe="$programs/${app}/${executable}"
          fi
          # Let Qt use the configured Wine DPI once, in both drawing and hit testing.
          export WINEQT_QPA_PLATFORM=windows:dpiawareness=1
          export WINEDLLOVERRIDES="msvcp140,msvcp140_1,msvcp140_2,vcruntime140=n,b''${WINEDLLOVERRIDES:+;$WINEDLLOVERRIDES}"
          ${lib.optionalString (executable == "phBot.exe") ''
            if [[ ''${exe##*/} == phBot.exe ]]; then
              args=(--fontsize 12)
            fi
          ''}
        '';
      phbot = mkPhBotLauncher "phbot" "phBot" "phBot.exe" [
        "phBot.exe"
        "phBot.dll"
      ];
      manager = mkPhBotLauncher "phbot-manager" "phBot Manager" "Manager.exe" [ "Manager.exe" ];
      pasteExe = pkgs.pkgsCross.mingw-msvcrt-x86_64.stdenv.mkDerivation {
        name = "lsro-paste-windows";
        dontUnpack = true;
        dontConfigure = true;
        dontInstall = true;
        buildPhase = ''
          mkdir -p "$out/bin"
          $CC -std=c11 -Wall -Wextra -Werror -Os -static -municode \
            ${./lsro-paste.c} -o "$out/bin/lsro-paste.exe" -luser32
        '';
      };
      paste = pkgs.writeShellApplication {
        name = "lsro-paste";
        runtimeInputs = [
          config.wayland.windowManager.niri.package
          pkgs.jq
          pkgs.wl-clipboard
          pkgs.glibc.bin
        ];
        text = ''
          desktop=$(niri msg --json focused-window | jq -er '
            if .app_id == "lsro" or (.app_id == "explorer.exe" and .title == "Legion - Wine Desktop") then "Legion"
            elif .app_id == "sro_client.exe" then "Default"
            else empty end') || exit 0
          export WINEPREFIX=${lib.escapeShellArg prefix} WINEDEBUG=-all
          wl-paste --type text --no-newline | iconv -f UTF-8 -t UTF-16LE | \
            ${wine}/bin/wine ${pasteExe}/bin/lsro-paste.exe "$desktop"
        '';
      };
    in
    {
      home.packages = [
        lsro
        phbot
        manager
      ];
      wayland.windowManager.niri.settings = {
        binds."Mod+Ctrl+V" = {
          _props = {
            repeat = false;
            hotkey-overlay-title = "Type clipboard into Legion";
          };
          spawn = [ (lib.getExe paste) ];
        };
        _children = [
          {
            window-rule._children = [
              { match._props.app-id = "^lsro$"; }
              { open-floating = false; }
              { open-fullscreen = false; }
              { open-maximized = false; }
              { default-column-width.fixed = gameWindow.width; }
              { default-window-height.fixed = gameWindow.height; }
            ];
          }
          {
            window-rule._children = [
              { match._props.app-id = "(?i)^(silkroad|sro_client|phbot)\\.exe$"; }
              {
                match._props = {
                  app-id = "(?i)^manager\\.exe$";
                  title = "^Manager v.*ProjectHax";
                };
              }
              { open-floating = false; }
              { open-fullscreen = false; }
              { open-maximized = false; }
              { default-column-width.proportion = 0.55; }
            ];
          }
          {
            window-rule._children = [
              {
                match._props = {
                  app-id = "(?i)^manager\\.exe$";
                  title = "^(Set Password|Enter Password|Decryption Error|Close Confirmation)$";
                };
              }
              { open-floating = true; }
              { open-focused = true; }
            ];
          }
          {
            window-rule._children = [
              {
                match._props = {
                  app-id = "^explorer\\.exe$";
                  title = "^Legion - Wine Desktop$";
                };
              }
              { open-floating = false; }
              { open-fullscreen = false; }
              { open-maximized = false; }
              { default-column-width.fixed = builtins.ceil (2048 / scale); }
              { default-window-height.fixed = builtins.ceil (1200 / scale); }
            ];
          }
        ];
      };
      xdg.dataFile."applications/lsro.desktop".source =
        "${config.home.path}/share/applications/lsro.desktop";
      xdg.desktopEntries = {
        lsro = {
          name = "LSRO Legion";
          genericName = "Silkroad Online";
          settings.Keywords = "Silkroad;Legion;";
          exec = lib.getExe lsro;
          categories = [ "Game" ];
        };
        phbot = {
          name = "phBot";
          settings.StartupWMClass = "phbot.exe";
          exec = lib.getExe phbot;
          categories = [ "Game" ];
        };
        phbot-manager = {
          name = "phBot Manager";
          settings.StartupWMClass = "manager.exe";
          exec = lib.getExe manager;
          categories = [ "Game" ];
        };
      };
    };
}
