_: {
  home.gui =
    { config, lib, ... }:
    let
      outputs = lib.throwIfNot (
        config.dendritic.niri.outputs != null
      ) "The GUI profile requires host-specific Niri output facts." config.dendritic.niri.outputs;
      chatOutput = outputs.portrait or outputs.secondary;
      chatIsPortrait = chatOutput.transform.rotation == 90 || chatOutput.transform.rotation == 270;
      chatWindowSizing =
        if chatIsPortrait then { open-maximized = true; } else { default-column-width.proportion = 0.5; };
    in
    {
      programs.niri.settings.window-rules = [
        (
          {
            matches = [
              {
                at-startup = true;
                app-id = "(?i)^discord$";
              }
            ];
            open-on-workspace = "chat";
          }
          // chatWindowSizing
        )
        (
          {
            matches = [
              {
                at-startup = true;
                app-id = "^org\\.telegram\\.desktop$";
              }
            ];
            excludes = [
              {
                app-id = "^org\\.telegram\\.desktop$";
                title = "^Media viewer$";
              }
            ];
            open-on-workspace = "chat";
          }
          // chatWindowSizing
        )
        {
          matches = [
            {
              app-id = "^org\\.telegram\\.desktop$";
              title = "^Media viewer$";
            }
          ];
          open-floating = true;
        }
        {
          matches = [
            {
              at-startup = true;
              app-id = "^steam$";
              title = "^Steam$";
            }
          ];
          open-on-workspace = "steam";
          open-maximized = true;
        }
        {
          matches = [
            {
              app-id = "^steam$";
              title = "^notificationtoasts";
            }
          ];
          open-floating = true;
          open-focused = false;
        }
        {
          matches = [
            {
              app-id = "(?i)^(1password|onepassword)$";
            }
          ];
          open-on-output = outputs.primary.identifier;
          open-maximized = true;
          block-out-from = "screencast";
        }
        {
          matches = [
            {
              app-id = "^firefox$";
              title = "^Picture-in-Picture$";
            }
          ];
          open-floating = true;
          default-column-width.fixed = 480;
          default-window-height.fixed = 270;
          default-floating-position = {
            x = 32;
            y = 32;
            relative-to = "bottom-left";
          };
        }
        {
          matches = [
            {
              app-id = "^(io\\.github\\.Qalculate\\.qalculate-qt|qalculate-qt)$";
            }
            {
              app-id = "^com\\.gabm\\.satty$";
            }
          ];
          open-floating = true;
        }
        {
          matches = [
            { app-id = "^steam_app_.*"; }
            { app-id = "^gamescope$"; }
            # Wine's Wayland driver uses the executable name as the app ID.
            { app-id = "\\.exe$"; }
          ];
          # The launcher's uneven redraws must not drive VRR.
          excludes = [ { app-id = "^battle\\.net\\.exe$"; } ];
          variable-refresh-rate = true;
        }
      ];
    };
}
