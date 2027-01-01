{ config, inputs, ... }:
let
  hosts = config.dendritic.hosts;
in
{
  nixos.modules.niri-greeter =
    {
      config,
      lib,
      ...
    }:
    let
      outputs =
        lib.throwIfNot (hosts.${config.networking.hostName}.niri.outputs != null)
          "The Niri greeter requires host-specific output settings."
          hosts.${config.networking.hostName}.niri.outputs;
      rotationName =
        rotation:
        {
          "0" = "normal";
          "90" = "90";
          "180" = "180";
          "270" = "270";
        }
        .${toString rotation};
      renderOutput = output: ''
        output ${builtins.toJSON output.identifier} {
            mode "${toString output.mode.width}x${toString output.mode.height}@${toString output.mode.refresh}"
            scale ${toString output.scale}
            position x=${toString output.position.x} y=${toString output.position.y}
            transform "${rotationName output.transform.rotation}"
            ${lib.optionalString output.focusAtStartup "focus-at-startup"}
        }
      '';
      greeterCustomConfig = ''
        ${lib.concatMapStringsSep "\n" renderOutput (builtins.attrValues outputs)}

        environment {
            DMS_RUN_GREETER "1"
        }

        input {
            keyboard {
                xkb {
                    layout ${builtins.toJSON config.services.xserver.xkb.layout}
                }
                numlock
            }
        }

        cursor {
            xcursor-theme "Adwaita"
            xcursor-size 24
        }

        hotkey-overlay {
            skip-at-startup
        }

        prefer-no-csd

        gestures {
            hot-corners {
                off
            }
        }

        layout {
            background-color "#000000"
        }

        xwayland-satellite {
            off
        }
      '';
    in
    {
      imports = [ inputs.dux-greeter.nixosModules.dank-greeter ];

      assertions = [
        {
          assertion = config.programs.niri.enable;
          message = "The Niri greetd session requires programs.niri.enable.";
        }
        {
          assertion = config.programs.uwsm.enable;
          message = "The Niri greetd session requires programs.uwsm.enable.";
        }
        {
          assertion = builtins.hasAttr "niri" config.programs.uwsm.waylandCompositors;
          message = "The Niri greetd session requires a UWSM Niri compositor definition.";
        }
      ];

      # Steam ignores SIGTERM, so the default 90s stop timeout stalls every
      # logout, restart, and shutdown on a blank console after Niri exits.
      systemd.user.settings.Manager.DefaultTimeoutStopSec = "10s";

      users.users.greeter = {
        home = "/var/lib/greeter";
        createHome = true;
      };

      services.displayManager.defaultSession = "niri-uwsm";

      programs.dms-greeter = {
        enable = true;
        compositor = {
          name = "niri";
          package = config.programs.niri.package;
          customConfig = greeterCustomConfig;
        };
        configHome = config.dendritic.primaryUser.homeDirectory;
      };
    };
}
