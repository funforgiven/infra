{ config, lib, ... }:
{
  perSystem =
    { pkgs, system, ... }:
    let
      host = config.dendritic.hosts.workstation;
      username = config.users.${host.user}.username;
      home = config.flake.homeConfigurations."${username}@workstation".config;
    in
    {
      checks = lib.mkIf (system == host.system) {
        home-midi = pkgs.runCommandLocal "home-midi-check" { } ''
          ${pkgs.python3}/bin/python3 ${./tests.py} ${./controls.py}
          ${lib.getExe home.dendritic.homeMidiPackage} trigger room-light --dry-run
          ${lib.getExe home.dendritic.homeMidiPackage} trigger room-airflow --dry-run
          touch "$out"
        '';
      };
    };
}
