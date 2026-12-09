{
  config,
  lib,
  ...
}:
let
  clusterInventory = builtins.fromJSON (builtins.readFile ../hosts/cluster/inventory.example.json);
  workstationFeatures = [
    "boot"
    "efi"
    "disko"
    "workstation-example-hardware"
    "amd-desktop"
    "amd-x3d"
    "gpu"
    "nvidia"
    "funforgiven-locale"
    "funforgiven-time"
    "networking"
    "homelab-management"
    "nix"
    "funforgiven-account"
    "sudo"
    "fish"
    "udisks"
    "zed"
    "power"
    "storage"
    "zram"
    "audio"
    "audio-channels"
    "rodecaster-duo"
    "obsbot-tiny3"
    "fonts"
    "funforgiven-input"
    "session-env"
    "niri-portals"
    "qt"
    "firefox"
    "onepassword"
    "syncthing"
    "gaming"
    "minecraft"
    "niri"
    "niri-greeter"
    "polkit-agent"
    "stylix"
  ];
in
{
  nixos.modules.workstation-example-hardware = {
    disko.devices.disk.main = {
      type = "disk";
      device = "/dev/disk/by-id/example-nvme-root";
      content = {
        type = "gpt";
        partitions = {
          ESP = {
            size = "1G";
            type = "EF00";
            content = {
              type = "filesystem";
              format = "vfat";
              mountpoint = "/boot";
            };
          };
          root = {
            size = "100%";
            content = {
              type = "btrfs";
              subvolumes."/@".mountpoint = "/";
            };
          };
        };
      };
    };
    users.users.funforgiven.openssh.authorizedKeys.keys = [
      "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIExampleFixtureHostKey"
    ];
    boot.initrd.availableKernelModules = [
      "nvme"
      "xhci_pci"
      "ahci"
      "usbhid"
      "sd_mod"
    ];
  };

  dendritic.homelab.clusterAdminSshPubKeys = [
    "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIExampleFixtureClusterAdminKey"
  ];

  dendritic.hosts = {
    workstation = {
      system = "x86_64-linux";
      stateVersion = "25.11";
      user = "funforgiven";
      homeProfiles = [
        "base"
        "gui"
      ];
      features = workstationFeatures;

      niri.outputs = {
        primary = {
          connector = "DP-1";
          identifier = "Example Display Primary 0001";
          mode = {
            width = 3840;
            height = 2160;
            refresh = 240.000;
          };
          scale = 1.5;
          position = {
            x = 2560;
            y = 0;
          };
          transform.rotation = 0;
          variableRefreshRate = "on-demand";
          focusAtStartup = true;
        };

        secondary = {
          connector = "HDMI-A-2";
          identifier = "Example Display Secondary 0002";
          mode = {
            width = 3840;
            height = 2160;
            refresh = 160.001;
          };
          scale = 1.5;
          position = {
            x = 0;
            y = 0;
          };
          transform.rotation = 0;
          variableRefreshRate = "on-demand";
          focusAtStartup = false;
        };
      };

      polkit.agent = "kde";
    };
  }
  // lib.mapAttrs (_: _: {
    system = "x86_64-linux";
    stateVersion = "26.05";
    user = "funforgiven";
    homeProfiles = [ ];
    features = [
      "services-server-common"
      "homelab-cluster-host"
    ];
  }) clusterInventory.hosts;

  flake.diskoConfigurations = lib.mapAttrs (
    name: _:
    let
      configuration = config.dendritic.homelab.mkClusterDisko {
        hostName = name;
        inventoryFile = ../hosts/cluster/inventory.example.json;
      };
    in
    {
      inherit (configuration) disko;
    }
  ) clusterInventory.hosts;
}
