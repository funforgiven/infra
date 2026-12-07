{ config, lib, ... }:
{
  perSystem =
    { pkgs, system, ... }:
    {
      checks = lib.mkIf (system == config.dendritic.hosts.workstation.system) {
        rodecaster-duo-ucm = pkgs.runCommandLocal "rodecaster-duo-ucm-check" { } ''
          ${pkgs.python3}/bin/python3 ${../workstation/rodecaster-duo/check-ucm.py} \
            ${config.flake.nixosConfigurations.workstation.config.system.build.rodecaster-duo-ucm} \
            ${pkgs.alsa-lib}/lib/libasound.so.2
          touch "$out"
        '';
      };
    };
}
