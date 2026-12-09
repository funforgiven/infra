_:
let
  homelabHostKeys = builtins.fromJSON (builtins.readFile ../../machines/ssh-host-keys.json);
in
{
  dendritic.nixpkgs.allowUnfreePackages = [ "winbox" ];

  nixos.modules.homelab-management = _: {
    # Ansible and interactive OpenSSH both use the standard global trust file.
    programs.ssh.knownHosts = builtins.mapAttrs (_: hostKey: {
      inherit (hostKey) hostNames publicKey;
    }) homelabHostKeys;

    programs.winbox.enable = true;

    # Podman for local image builds and tests.
    virtualisation.podman.enable = true;
  };
}
