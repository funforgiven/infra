_: {
  home.gui =
    { config, lib, ... }:
    let
      outputs = lib.throwIfNot (
        config.dendritic.niri.outputs != null
      ) "The GUI profile requires host-specific Niri output facts." config.dendritic.niri.outputs;
      chatOutput = outputs.portrait or outputs.secondary;
    in
    {
      programs.niri.settings.workspaces = {
        "01-chat" = {
          name = "chat";
          open-on-output = chatOutput.identifier;
        };
        "03-steam" = {
          name = "steam";
          open-on-output = outputs.primary.identifier;
        };
      };
    };
}
