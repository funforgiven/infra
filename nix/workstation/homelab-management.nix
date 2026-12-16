{ config, lib, ... }:
let
  hostKeysFile = config.dendritic.homelab.sshHostKeysFile;
  homelabHostKeys =
    if hostKeysFile != null then builtins.fromJSON (builtins.readFile hostKeysFile) else { };
in
{
  dendritic.nixpkgs.allowUnfreePackages = [ "winbox" ];

  nixos.modules.homelab-management = _: {
    # Ansible and interactive OpenSSH both use the standard global trust file.
    programs.ssh.knownHosts = lib.mkIf (hostKeysFile != null) (
      builtins.mapAttrs (_: hostKey: {
        inherit (hostKey) hostNames publicKey;
      }) homelabHostKeys
    );

    # Keep recovery names available before Kubernetes and its DNS come back.
    networking.hostFiles = [ config.dendritic.homelab.managementHostsFile ];
    programs.winbox.enable = true;

    # Podman for local image builds and tests.
    virtualisation.podman.enable = true;
  };
}
