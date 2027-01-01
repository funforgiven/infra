{
  config,
  inputs,
  lib,
  ...
}:
let
  homelab = config.dendritic.homelab;
in
{
  perSystem =
    { pkgs, ... }:
    {
      packages.cluster-systems = pkgs.linkFarm "cluster-systems" (
        lib.mapAttrs (
          name: _: config.flake.nixosConfigurations.${name}.config.system.build.toplevel
        ) (lib.importJSON homelab.clusterInventoryFile).hosts
      );
    };

  dendritic.homelab.mkClusterDisko =
    {
      hostName,
      inventoryFile ? homelab.clusterInventoryFile,
    }:
    import ./_disks.nix {
      config.networking.hostName = hostName;
      inherit inventoryFile lib;
    };

  nixos.modules.homelab-cluster-host.imports = [
    inputs.disko.nixosModules.disko
    inputs.comin.nixosModules.comin
    (
      { lib, pkgs, ... }:
      {
        services.comin.package =
          lib.mkDefault
            inputs.comin.packages.${pkgs.stdenv.hostPlatform.system}.comin;
      }
    )
    (
      {
        config,
        lib,
        pkgs,
        ...
      }:
      import ./_common.nix {
        inherit
          config
          homelab
          lib
          pkgs
          ;
      }
    )
    (
      {
        config,
        lib,
        ...
      }:
      import ./_disks.nix {
        inherit config lib;
        inventoryFile = homelab.clusterInventoryFile;
      }
    )
  ];
}
