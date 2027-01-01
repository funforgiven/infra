{ config, ... }:
let
  physicalLayout = config.dendritic.input.physicalXkbLayout;
  fcitxGroupName = config.dendritic.input.fcitxGroupName;
in
{
  config.home.gui =
    {
      config,
      lib,
      pkgs,
      ...
    }:
    let
      desiredFcitxGlobalOptions = {
        Hotkey = {
          EnumerateWithTriggerKeys = false;
          EnumerateSkipFirst = true;
        };
        "Hotkey/TriggerKeys" = { };
        "Hotkey/AltTriggerKeys" = { };
        "Hotkey/ActivateKeys" = { };
        "Hotkey/DeactivateKeys" = { };
        "Hotkey/EnumerateForwardKeys" = { };
        "Hotkey/EnumerateBackwardKeys" = { };
        "Hotkey/EnumerateGroupForwardKeys" = { };
        "Hotkey/EnumerateGroupBackwardKeys" = { };
        Behavior = {
          ActiveByDefault = false;
          ShareInputState = "All";
          PreeditEnabledByDefault = true;
          ShowInputMethodInformation = true;
          CompactInputMethodInformation = true;
          PreloadInputMethod = true;
        };
      };
      desiredFcitxProfile = {
        GroupOrder."0" = fcitxGroupName;
        "Groups/0" = {
          Name = fcitxGroupName;
          "Default Layout" = physicalLayout;
          DefaultIM = "mozc";
        };
        "Groups/0/Items/0".Name = "keyboard-${physicalLayout}";
        "Groups/0/Items/1" = {
          Name = "mozc";
          Layout = "us";
        };
      };
      niriKeyboard = config.wayland.windowManager.niri.settings.input.keyboard;
      niriBinds = config.wayland.windowManager.niri.settings.binds;
      bindHasLayoutSwitch =
        bind:
        builtins.isAttrs bind
        && (
          builtins.hasAttr "switch-layout" bind
          || (builtins.isAttrs (bind.press or null) && builtins.hasAttr "switch-layout" bind.press)
          || (builtins.isAttrs (bind.release or null) && builtins.hasAttr "switch-layout" bind.release)
        );
      niriHasLayoutSwitch = lib.any bindHasLayoutSwitch (builtins.attrValues niriBinds);
      fcitxSettings = config.i18n.inputMethod.fcitx5.settings;
    in
    {
      assertions = [
        {
          assertion = niriKeyboard.xkb.layout == physicalLayout && !niriHasLayoutSwitch;
          message = "Niri must keep one fixed physical layout and must not own language-switching binds.";
        }
        {
          assertion = fcitxSettings.globalOptions == desiredFcitxGlobalOptions;
          message = "Fcitx language switching must be tray-only, with no global state-changing hotkeys.";
        }
        {
          assertion = fcitxSettings.inputMethod == desiredFcitxProfile;
          message = "Fcitx must expose exactly direct physical-layout input followed by Mozc with internal US romaji mapping.";
        }
      ];

      i18n.inputMethod = {
        enable = true;
        type = "fcitx5";

        fcitx5 = {
          addons = [ pkgs.fcitx5-mozc ];
          waylandFrontend = true;

          settings = {
            globalOptions = desiredFcitxGlobalOptions;
            inputMethod = desiredFcitxProfile;

            addons = {
              classicui.globalSection = {
                Font = "Rubik 11";
                Theme = "dms";
                DarkTheme = "dms";
                UseDarkTheme = true;
              };

              mozc.globalSection = {
                InitialMode = "Hiragana";
                InputState = "All";
                Vertical = true;
              };
            };
          };
        };
      };

      wayland.windowManager.niri.settings = {
        environment = {
          GLFW_IM_MODULE = "ibus";
          QT_IM_MODULE = "fcitx";
          QT_IM_MODULES = "wayland;fcitx";
          SDL_IM_MODULE = "fcitx";
          XMODIFIERS = "@im=fcitx";
        };

        input = {
          keyboard = {
            numlock = { };
            repeat-delay = 300;
            repeat-rate = 50;
            xkb.layout = physicalLayout;
          };

          mouse.accel-profile = "flat";
        };
      };

      home.sessionVariables = {
        QT_IM_MODULE = "fcitx";
        QT_IM_MODULES = "wayland;fcitx";
      };

      systemd.user.services.fcitx5-daemon = {
        Unit = {
          ConditionEnvironment = "WAYLAND_DISPLAY";
          Requisite = [ "graphical-session.target" ];
        };
        Service = {
          PassEnvironment = [ "WAYLAND_DISPLAY" ];
          Restart = "on-failure";
          RestartSec = "2s";
          Slice = "session-graphical.slice";
        };
      };

      xdg.configFile."autostart/org.fcitx.Fcitx5.desktop".text = ''
        [Desktop Entry]
        Hidden=true
      '';
    };
}
