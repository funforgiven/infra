{
  config,
  inputs,
  ...
}:
let
  configuredWallpaper = config.dendritic.wallpaper.image;
  defaultWallpaper =
    if configuredWallpaper != null then configuredWallpaper else ../../style/default-wallpaper.png;
  audioChannels = map (channel: {
    inherit (channel)
      bridgeName
      id
      isDefault
      label
      sinkName
      ;
  }) config.dendritic.audio.channels;
in
{
  nixos.modules.dms =
    { ... }:
    {
      imports = [
        inputs.dms.nixosModules.dank-material-shell
        inputs.dux-files.nixosModules.dux-files
      ];

      programs.dank-material-shell = {
        enable = true;
        systemd.enable = false;
        enableSystemMonitoring = true;
        enableDynamicTheming = true;
        enableAudioWavelength = true;
        enableVPN = false;
        enableCalendarEvents = false;
      };

      programs.dux-files = {
        enable = true;
        systemd.enable = false;
        portal = {
          enable = true;
          # portals.nix owns the explicit niri portal table.
          preferred = false;
          desktop = "niri";
        };
      };

      # Weather and Night Mode are disabled, so geoclue2 is unused.
      services.geoclue2.enable = false;
    };

  home.gui =
    {
      config,
      lib,
      pkgs,
      ...
    }:
    let
      uwsmApp = lib.getExe' pkgs.uwsm "uwsm-app";
      audioController = lib.getExe' config.dendritic.audioControllerPackage "funforgiven-audioctl";
      cameraController = lib.getExe config.dendritic.cameraControllerPackage;
      baseDms = config.programs.dank-material-shell.package;
      # Upstream DMS 2.3 has no toggle for dock hover window previews, and its
      # Niri toplevel wrapper routes activate() through Niri IPC FocusWindow
      # (which warps the pointer across monitors) instead of Wayland's
      # wlr-foreign-toplevel activate (which Niri handles without warping).
      dmsQml = pkgs.runCommandLocal "dms-qml-patched" { } ''
        mkdir -p "$out"
        for entry in ${baseDms}/share/quickshell/dms/*; do
          name="$(basename "$entry")"
          if [ "$name" = "Services" ]; then
            cp -r --no-preserve=mode "$entry" "$out/$name"
          elif [ -f "$entry" ]; then
            cp --no-preserve=mode "$entry" "$out/$name"
          else
            ln -s "$entry" "$out/$name"
          fi
        done
        substituteInPlace "$out/Services/WindowCaptureService.qml" \
          --replace-fail \
            'readonly property bool available: capturesToplevels || capturesExtToplevels' \
            'readonly property bool available: false'
        substituteInPlace "$out/Services/NiriService.qml" \
          --replace-fail \
            'return NiriService.focusWindow(niriWindow.id);' \
            'if (bestMatch.activate) { bestMatch.activate(); return true; } return NiriService.focusWindow(niriWindow.id);'
      '';
      initialSessionJson = pkgs.writeText "dms-initial-session.json" (
        builtins.toJSON {
          isLightMode = false;
          wallpaperPath = "${defaultWallpaper}";
          dockPins = {
            dock = [
              "firefox"
              "dev.duxlabs.files"
              "org.telegram.desktop"
              "discord"
            ];
          };
        }
      );
    in
    {
      imports = [
        inputs.dms.homeModules.dank-material-shell
        inputs.dux-files.homeModules.dux-files
        inputs.dsearch.homeModules.dsearch
      ];

      programs.dsearch.enable = true;

      programs.dux-files = {
        enable = true;
        systemd = {
          enable = true;
          target = "graphical-session.target";
        };
        portal.enable = false;
      };

      programs.dank-material-shell = {
        enable = true;
        systemd = {
          enable = true;
          target = "graphical-session.target";
          restartIfChanged = true;
        };

        enableSystemMonitoring = true;
        enableDynamicTheming = true;
        enableAudioWavelength = true;
        enableVPN = false;
        enableCalendarEvents = false;

        clipboardSettings = {
          disabled = true;
        };

        managePluginSettings = true;

        plugins = {
          audioRouter = {
            enable = true;
            src = ./plugins/audio-router;
            settings = {
              inherit audioController;
              channels = audioChannels;
            };
          };

          obsbotCamera = {
            enable = true;
            src = ./plugins/obsbot-camera;
            settings = {
              inherit cameraController;
            };
          };
        };

        settings = {
          currentThemeName = "dynamic";
          matugenScheme = "scheme-tonal-spot";
          generateThemeAtStartup = true;
          syncModeWithPortal = true;

          fontFamily = "Rubik";
          displayFontFamily = "Rubik";
          monoFontFamily = "JetBrains Mono";
          lockScreenFontFamily = "Rubik";
          iconThemeDark = "dux-icons";
          iconThemeLight = "dux-icons";

          launchPrefix = "${uwsmApp} -t service -s a -p KillMode=mixed --";

          blurEnabled = true;
          blurStrength = 4;
          blurredWallpaperLayer = true;
          blurWallpaperOnOverview = true;
          niriOverviewOverlayEnabled = true;
          audioVisualizerEnabled = true;

          fadeToDpmsEnabled = true;
          acMonitorTimeout = 900;
          acLockTimeout = 0;
          acSuspendTimeout = 0;
          lockBeforeSuspend = false;

          # RØDECaster Duo hardware faders own playback channel levels and mute.
          osdVolumeEnabled = false;
          osdMediaVolumeEnabled = false;
          osdAudioOutputEnabled = false;
          osdMicVolumeEnabled = false;
          osdMicMuteEnabled = false;

          # Suppress desktop notifications natively while DMS owns the D-Bus service.
          notificationHistoryEnabled = false;
          notificationHideFromScreenShare = true;
          notificationDndWhileScreenSharing = true;
          notificationRules = [
            {
              enabled = true;
              field = "appName";
              matchType = "regex";
              pattern = ".*";
              action = "ignore";
            }
          ];

          matugenTemplateGtk = true;
          matugenTemplateNiri = true;
          matugenTemplateQt5ct = false;
          matugenTemplateQt6ct = false;
          matugenTemplateQtengine = true;
          matugenTemplateKcolorscheme = true;
          matugenTemplateFcitx5 = true;
          matugenTemplateFoot = true;
          matugenTemplateZed = false;
          matugenTemplatePywalfox = true;
          matugenTemplateDgop = true;
          matugenTemplateFirefox = false;

          barConfigs = [
            {
              id = "default";
              name = "Main Bar";
              enabled = true;
              position = 0;
              screenPreferences = [ "all" ];
              showOnLastDisplay = true;
              widgetStyle = "pills";
              maximizeWidgetIcons = true;
              autoHide = false;
              visible = true;
              leftWidgets = [ "workspaceSwitcher" ];
              centerWidgets = [ "music" ];
              rightWidgets = [
                "systemTray"
                "audioRouter"
                "obsbotCamera"
                {
                  id = "sysmon";
                  enabled = true;
                  metrics = [
                    {
                      device = "cpu";
                      vals = [ "usage" ];
                    }
                    {
                      device = "memory";
                      vals = [ "used" ];
                    }
                  ];
                  separator = "separate";
                }
                "clock"
                "controlCenterButton"
                "powerMenuButton"
              ];
            }
          ];

          appIdSubstitutions = [
            {
              pattern = "com.discord.libdiscord";
              replacement = "discord";
              type = "exact";
            }
            {
              pattern = "Spotify";
              replacement = "spotify";
              type = "exact";
            }
            {
              pattern = "^steam_app_(\\d+)$";
              replacement = "steam_icon_$1";
              type = "regex";
            }
          ];

          dockConfigs = [
            {
              id = "dock";
              name = "Dock";
              enabled = true;
              screenPreferences = [ "all" ];
              showOnLastDisplay = true;
              position = 1;
              iconSize = 48;
              itemSpacing = 12;
              spacing = 10;
              autoHide = false;
              smartAutoHide = false;
              launcherEnabled = true;
              showRunningApps = true;
              groupByApp = true;
              separatePinnedAndRunningApps = false;
              showTrash = false;
            }
          ];
        };
      };

      systemd.user.services.dms = {
        Unit = {
          ConditionEnvironment = [
            "WAYLAND_DISPLAY"
            "NIRI_SOCKET"
          ];
          Before = [
            "app-graphical.slice"
            "tray.target"
          ];
          Requisite = [ "graphical-session.target" ];
          # Upstream DMS's Home Manager module does not wire restart triggers,
          # so sd-switch skips restarting dms.service on config/plugin edits.
          X-Restart-Triggers = [
            "${config.xdg.configFile."dms/settings.json".source}"
            "${config.xdg.configFile."dms/clsettings.json".source}"
            "${config.xdg.configFile."dms/plugin_settings.json".source}"
          ]
          ++ lib.mapAttrsToList (name: _: "${config.xdg.configFile."dms/plugins/${name}".source}") (
            lib.filterAttrs (_: plugin: plugin.enable) config.programs.dank-material-shell.plugins
          );
        };

        Service = {
          ExecStart = lib.mkForce "${lib.getExe baseDms} -c ${dmsQml} run --session";
          Slice = "session-graphical.slice";
        };
      };

      systemd.user.services.dfiles = {
        Unit = {
          After = [ "dms.service" ];
          ConditionEnvironment = [ "WAYLAND_DISPLAY" ];
          Requisite = [ "graphical-session.target" ];
        };

        Service = {
          Slice = lib.mkForce "app-graphical.slice";
          # Both qtengine and dux-go's default gtk3 fallback (used when unset)
          # set Qt's initial icon theme to a fixed dux-icons-dms-<hash>, which
          # disables dux-files's PortalService live iconTheme watcher.
          # xdgdesktopportal leaves Qt at "hicolor" so PortalService follows
          # portal icon-theme updates live on every wallpaper change.
          Environment = [
            "QT_QPA_PLATFORMTHEME=xdgdesktopportal"
            "QT_QPA_PLATFORMTHEME_QT6=xdgdesktopportal"
          ];
        };
      };

      # Seed mutable runtime files once so first login has a valid wallpaper,
      # dock pin set, Foot color include, and dms-colors.json path (preventing
      # dux-files from permanently falling back to the legacy cache path)
      # before DMS finishes matugen.
      home.activation.seedDmsRuntimeState = lib.hm.dag.entryAfter [ "writeBoundary" ] ''
        mkdir -p "${config.xdg.stateHome}/dms" "${config.xdg.cacheHome}/dms" "${config.xdg.configHome}/foot"
        if [ ! -e "${config.xdg.stateHome}/dms/session.json" ]; then
          install -m 0644 ${initialSessionJson} "${config.xdg.stateHome}/dms/session.json"
        fi
        if [ ! -e "${config.xdg.cacheHome}/dms/dms-colors.json" ]; then
          : > "${config.xdg.cacheHome}/dms/dms-colors.json"
        fi
        if [ ! -e "${config.xdg.configHome}/foot/dank-colors.ini" ]; then
          : > "${config.xdg.configHome}/foot/dank-colors.ini"
        fi
      '';
    };
}
