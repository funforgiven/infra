{ config, lib, ... }:
let
  homeAssistantHost = config.dendritic.homelab.homeAssistantHost;
  homeMidiActions = config.dendritic.homeMidi.actions;
in
{
  options.dendritic.homeMidi.actions = lib.mkOption {
    type = lib.types.attrsOf (
      lib.types.submodule {
        options = {
          cc = lib.mkOption {
            type = lib.types.ints.between 0 127;
            description = "MIDI Control Change number on channel 16.";
          };
          label = lib.mkOption {
            type = lib.types.singleLineStr;
            description = "Human-readable log label for the action.";
          };
          cooldown = lib.mkOption {
            type = lib.types.number;
            description = "Debounce interval in seconds.";
          };
        };
      }
    );
    default = {
      "room-light" = {
        cc = 106;
        label = "Room light toggle";
        cooldown = 0.3;
      };
      "room-airflow" = {
        cc = 107;
        label = "HVAC airflow toggle";
        cooldown = 2.0;
      };
    };
    description = "MIDI pad to Home Assistant webhook action bindings.";
  };

  config.home.gui =
    {
      config,
      lib,
      pkgs,
      ...
    }:
    let
      python = config.dendritic.midiPython;
      package = pkgs.writeShellApplication {
        name = "funforgiven-home-midi";
        text = ''
          export HOME_ASSISTANT_HOST=${lib.escapeShellArg homeAssistantHost}
          export HOME_MIDI_ACTIONS_JSON=${lib.escapeShellArg (builtins.toJSON homeMidiActions)}
          exec ${python}/bin/python3 ${./controls.py} "$@"
        '';
      };
    in
    {
      options.dendritic.homeMidiPackage = lib.mkOption {
        type = lib.types.package;
        readOnly = true;
        internal = true;
        description = "Duo MIDI controls for room lighting and HVAC airflow.";
      };

      config = {
        dendritic.homeMidiPackage = package;
        home.packages = [ package ];
        systemd.user.services.funforgiven-home-midi = {
          Unit = {
            Description = "RØDECaster Duo room light and HVAC controls";
            After = [ "graphical-session.target" ];
            PartOf = [ "graphical-session.target" ];
            Requisite = [ "graphical-session.target" ];
          };
          Service = {
            ExecStart = "${lib.getExe package} listen";
            LoadCredential = [ "ha-webhooks:/run/secrets/home-assistant-midi-webhooks" ];
            Restart = "on-failure";
            RestartSec = 2;
            NoNewPrivileges = true;
            RestrictSUIDSGID = true;
            Slice = "session-graphical.slice";
            UMask = "0077";
          };
          Install.WantedBy = [ "graphical-session.target" ];
        };
      };
    };
}
