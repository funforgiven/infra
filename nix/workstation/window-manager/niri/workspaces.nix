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
      wayland.windowManager.niri.settings._children = [
        {
          workspace = {
            _args = [ "chat" ];
            open-on-output = chatOutput.identifier;
          };
        }
        {
          workspace = {
            _args = [ "steam" ];
            open-on-output = outputs.primary.identifier;
          };
        }
      ];
    };
}
