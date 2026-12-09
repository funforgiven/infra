{
  config,
  lib,
  ...
}:
{
  options.dendritic = {
    workstationCheckHost = lib.mkOption {
      type = lib.types.singleLineStr;
      default = "workstation";
      description = "Dendritic host name evaluated by workstation subsystem checks.";
    };

    wallpaper = {
      path = lib.mkOption {
        type = lib.types.str;
        default = "";
        description = "Optional absolute path of the personal wallpaper locked by a deployment flake.";
      };

      image = lib.mkOption {
        type = lib.types.nullOr lib.types.path;
        default = null;
        description = "Wallpaper image path for Stylix; null generates a deterministic dark placeholder.";
      };
    };

    homelab = {
      domain = lib.mkOption {
        type = lib.types.singleLineStr;
        default = "example.invalid";
        description = "Primary DNS domain for homelab services.";
      };

      b2Bucket = lib.mkOption {
        type = lib.types.singleLineStr;
        default = "homelab-recovery-example";
        description = "Backblaze B2 bucket name used for cluster etcd backups.";
      };

      homeAssistantHost = lib.mkOption {
        type = lib.types.singleLineStr;
        default = "home.${config.dendritic.homelab.domain}";
        description = "Hostname for Home Assistant desktop integrations.";
      };

      deskPresenceEntity = lib.mkOption {
        type = lib.types.singleLineStr;
        default = "binary_sensor.desk_presence";
        description = "Home Assistant entity ID for optional desk presence detection.";
      };

      timeZone = lib.mkOption {
        type = lib.types.singleLineStr;
        default = "UTC";
        description = "Default time zone for cluster hosts.";
      };

      managementGatewayIp = lib.mkOption {
        type = lib.types.singleLineStr;
        default = "10.0.20.131";
        description = "Management Envoy Gateway IP reached by the Matrix auth proxy.";
      };

      matrixMasProviderId = lib.mkOption {
        type = lib.types.singleLineStr;
        default = "01EXAMPLE00000000000000000";
        description = "ULID of the Matrix Authentication Service upstream OIDC provider.";
      };

      clusterInventoryFile = lib.mkOption {
        type = lib.types.path;
        default = ../hosts/cluster/inventory.example.json;
        description = "Path to the cluster host inventory JSON.";
      };

      clusterAuthConfigFile = lib.mkOption {
        type = lib.types.path;
        default = ../hosts/cluster/authentication.example.yaml;
        description = "Path to the K3s OIDC AuthenticationConfiguration YAML.";
      };

      clusterSecretsDir = lib.mkOption {
        type = lib.types.nullOr lib.types.path;
        default = null;
        description = "Directory containing cluster secrets.sops.yaml and per-node <host>.sops.yaml files.";
      };

      recoveryAgePubFile = lib.mkOption {
        type = lib.types.nullOr lib.types.path;
        default = null;
        description = "Path to the public hybrid age recovery recipient used to encrypt etcd backup exports.";
      };

      sshHostKeysFile = lib.mkOption {
        type = lib.types.nullOr lib.types.path;
        default = null;
        description = "Optional path to pinned SSH host keys JSON for homelab hosts.";
      };

      clusterAdminSshPubKeys = lib.mkOption {
        type = lib.types.listOf lib.types.singleLineStr;
        default = [ ];
        description = "Authorized operator SSH public keys installed on cluster hosts.";
      };

      mkClusterDisko = lib.mkOption {
        type = lib.types.functionTo lib.types.raw;
        readOnly = true;
        internal = true;
        description = "Build a disko configuration for a cluster host from an inventory file.";
      };
    };
  };
}
