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
        if chatIsPortrait then
          [ { open-maximized = true; } ]
        else
          [ { default-column-width.proportion = 0.5; } ];
    in
    {
      wayland.windowManager.niri.settings._children = [
        {
          window-rule._children = [
            {
              match._props = {
                at-startup = true;
                app-id = "(?i)^(com\\.discord\\.libdiscord|discord)$";
              };
            }
            { open-on-workspace = "chat"; }
          ]
          ++ chatWindowSizing;
        }
        {
          window-rule._children = [
            {
              match._props = {
                at-startup = true;
                app-id = "^org\\.telegram\\.desktop$";
              };
            }
            {
              exclude._props = {
                app-id = "^org\\.telegram\\.desktop$";
                title = "^Media viewer$";
              };
            }
            { open-on-workspace = "chat"; }
          ]
          ++ chatWindowSizing;
        }
        {
          window-rule._children = [
            {
              match._props = {
                app-id = "^org\\.telegram\\.desktop$";
                title = "^Media viewer$";
              };
            }
            { open-floating = true; }
          ];
        }
        {
          window-rule._children = [
            {
              match._props = {
                at-startup = true;
                app-id = "^steam$";
                title = "^Steam$";
              };
            }
            { open-on-workspace = "steam"; }
            { open-maximized = true; }
          ];
        }
        {
          window-rule._children = [
            {
              match._props = {
                app-id = "^steam$";
                title = "^notificationtoasts";
              };
            }
            { open-floating = true; }
            { open-focused = false; }
          ];
        }
        {
          window-rule._children = [
            {
              match._props.app-id = "(?i)^(1password|onepassword)$";
            }
            { open-on-output = outputs.primary.identifier; }
            { open-maximized = true; }
            { block-out-from = "screencast"; }
          ];
        }
        {
          window-rule._children = [
            {
              match._props = {
                app-id = "^firefox$";
                title = "^Picture-in-Picture$";
              };
            }
            { open-floating = true; }
            { default-column-width.fixed = 480; }
            { default-window-height.fixed = 270; }
            {
              default-floating-position._props = {
                x = 32;
                y = 32;
                relative-to = "bottom-left";
              };
            }
          ];
        }
        {
          window-rule._children = [
            {
              match._props.app-id = "^(io\\.github\\.Qalculate\\.qalculate-qt|qalculate-qt)$";
            }
            { open-floating = true; }
          ];
        }
        {
          window-rule = {
            variable-refresh-rate = "fullscreen-only";
          };
        }
      ];
    };
}
