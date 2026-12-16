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

      r2Endpoint = lib.mkOption {
        type = lib.types.singleLineStr;
        default = "0123456789abcdef0123456789abcdef.r2.cloudflarestorage.com";
        description = "Cloudflare R2 S3-compatible endpoint host for cluster etcd backups.";
      };

      r2EtcdBucket = lib.mkOption {
        type = lib.types.singleLineStr;
        default = "homelab-example-homelab-etcd";
        description = "Cloudflare R2 bucket name used for cluster etcd backups.";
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

      managementHostsFile = lib.mkOption {
        type = lib.types.path;
        default = ../../cluster/infrastructure/dns/management.hosts;
        description = "Administrative recovery names shared with internal CoreDNS.";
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

      atticPublicKey = lib.mkOption {
        type = lib.types.nullOr lib.types.singleLineStr;
        default = null;
        description = "Optional public signing key for the in-cluster Attic binary cache (homelab:<base64>).";
      };

      cominRepoUrl = lib.mkOption {
        type = lib.types.nullOr lib.types.singleLineStr;
        default = null;
        description = "Optional SSH Git URL pulled by Comin in boot-only mode on cluster hosts.";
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
