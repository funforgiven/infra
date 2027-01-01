_: {
  home.gui =
    { config, lib, ... }:
    let
      rawOutputs = lib.throwIfNot (
        config.dendritic.niri.outputs != null
      ) "The GUI profile requires host-specific Niri output facts." config.dendritic.niri.outputs;
      requiredRoles = [
        "primary"
        "secondary"
      ];
      missingRoles = builtins.filter (role: !(builtins.hasAttr role rawOutputs)) requiredRoles;
      outputs =
        lib.throwIfNot (missingRoles == [ ])
          "The GUI profile is missing Niri output roles: ${lib.concatStringsSep ", " missingRoles}."
          rawOutputs;
      outputValues = builtins.attrValues outputs;
      rotationName =
        rotation:
        {
          "0" = "normal";
          "90" = "90";
          "180" = "180";
          "270" = "270";
        }
        .${toString rotation};
      renderOutput =
        output:
        {
          _args = [ output.identifier ];
          mode = "${toString output.mode.width}x${toString output.mode.height}@${toString output.mode.refresh}";
          inherit (output) scale;
          position._props = {
            inherit (output.position) x y;
          };
          transform = rotationName output.transform.rotation;
        }
        // lib.optionalAttrs (output.variableRefreshRate == "on-demand") {
          variable-refresh-rate._props.on-demand = true;
        }
        // lib.optionalAttrs (output.variableRefreshRate == true) {
          variable-refresh-rate = { };
        }
        // lib.optionalAttrs output.focusAtStartup {
          focus-at-startup = { };
        };
    in
    {
      assertions = [
        {
          assertion =
            lib.length (lib.unique (map (output: output.connector) outputValues)) == lib.length outputValues;
          message = "Niri runtime connector names must be unique.";
        }
        {
          assertion =
            lib.length (lib.unique (map (output: output.identifier) outputValues)) == lib.length outputValues;
          message = "Niri stable output identifiers must be unique.";
        }
        {
          assertion =
            outputs.primary.focusAtStartup && lib.count (output: output.focusAtStartup) outputValues == 1;
          message = "Exactly the primary Niri output must receive startup focus.";
        }
      ];

      wayland.windowManager.niri.settings._children = map (output: {
        output = renderOutput output;
      }) outputValues;
    };
}
