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
          ${pkgs.python3}/bin/python3 ${../workstation/home-midi/tests.py} ${../workstation/home-midi/controls.py}
          ${lib.getExe home.dendritic.homeMidiPackage} trigger room-light --dry-run
          ${lib.getExe home.dendritic.homeMidiPackage} trigger room-airflow --dry-run
          touch "$out"
        '';
        audio-midi = pkgs.runCommandLocal "audio-midi-check" { } ''
          ${pkgs.python3}/bin/python3 ${../workstation/audio-channels/tests/midi-router.test.py} \
            ${../workstation/audio-channels/midi-router.py}
          ${lib.getExe home.dendritic.audioMidiPackage} --help > /dev/null
          touch "$out"
        '';
      };
    };
}
