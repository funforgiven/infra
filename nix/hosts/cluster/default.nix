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
