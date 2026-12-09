{ config, lib, ... }:
{
  perSystem =
    { pkgs, system, ... }:
    let
      host = config.dendritic.hosts.${config.dendritic.workstationCheckHost};
      username = config.users.${host.user}.username;
      home =
        config.flake.homeConfigurations."${username}@${config.dendritic.workstationCheckHost}".config;
      actionNames = builtins.attrNames config.dendritic.homeMidi.actions;
    in
    {
      checks = lib.mkIf (system == host.system) {
        home-midi = pkgs.runCommandLocal "home-midi-check" { } ''
          ${pkgs.python3}/bin/python3 ${./tests.py} ${./controls.py}
          ${lib.concatMapStringsSep "\n" (
            action:
            "${lib.getExe home.dendritic.homeMidiPackage} trigger ${lib.escapeShellArg action} --dry-run"
          ) actionNames}
          touch "$out"
        '';
      };
    };
}
