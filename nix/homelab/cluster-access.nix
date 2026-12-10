{ config, lib, ... }:
let
  homelab = config.dendritic.homelab;
in
{
  perSystem =
    { pkgs, ... }:
    let
      accessPython = pkgs.python3.withPackages (ps: [
        ps.pyyaml
      ]);
    in
    {
      apps.cluster-access = {
        meta.description = "Run a command with an ephemeral homelab kubeconfig";
        program = "${
          pkgs.writeShellApplication {
            name = "cluster-access";
            runtimeInputs = [
              pkgs.openssh
              pkgs.kubectl
              accessPython
            ];
            text = ''
              export HOMELAB_INVENTORY=${homelab.clusterInventoryFile}
              ${lib.optionalString (
                homelab.sshHostKeysFile != null
              ) "export HOMELAB_HOST_KEYS=${homelab.sshHostKeysFile}"}
              exec ${accessPython}/bin/python ${../../ops/tools/cluster_access.py} "$@"
            '';
          }
        }/bin/cluster-access";
      };
    };
}
