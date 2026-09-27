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
          ${pkgs.python3}/bin/python3 ${../home-midi/tests.py} ${../home-midi/controls.py}
          ${lib.getExe home.dendritic.homeMidiPackage} trigger room-light --dry-run
          ${lib.getExe home.dendritic.homeMidiPackage} trigger room-airflow --dry-run
          touch "$out"
        '';
        audio-midi = pkgs.runCommandLocal "audio-midi-check" { } ''
          ${pkgs.python3}/bin/python3 ${../audio-channels/tests/midi-router.test.py} \
            ${../audio-channels/midi-router.py}
          ${lib.getExe home.dendritic.audioMidiPackage} --help > /dev/null
          touch "$out"
        '';
      };
    };
}
