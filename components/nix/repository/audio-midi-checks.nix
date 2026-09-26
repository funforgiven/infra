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
        audio-midi = pkgs.runCommandLocal "audio-midi-check" { } ''
          ${pkgs.python3}/bin/python3 ${../audio-channels/tests/midi-router.test.py} \
            ${../audio-channels/midi-router.py}
          ${lib.getExe home.dendritic.audioMidiPackage} --help > /dev/null
          touch "$out"
        '';
      };
    };
}
