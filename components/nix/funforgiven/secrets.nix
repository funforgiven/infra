{
  config,
  inputs,
  lib,
  ...
}:
let
  user = config.users.funforgiven;
  atollionWorkspace = "${user.homeDirectory}/dev/atollion";
  homelabHosts =
    (builtins.fromJSON (builtins.readFile ../../../deployments/homelab/hosts/inventory.json)).hosts;
  # Verification-only key for older signed commits.
  historicalSigningPublicKey = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIHj9lWCKgMOZg6K1QzZvNH0QYY4m0lA0l6A+E4wVdVMT historical-signing-key";
  apiTokensFile = ../../../secrets/api-tokens.yaml;
  operatorKeyNames = [
    "github-login"
    "git-signing"
    "pikvm-login"
    "unifi-login"
  ];
  githubSshKeyFile = ../../../secrets/github-ssh-key.sops;
  routerosSecretsFile = ../../../secrets/routeros.yaml;
  passwordHashesFile = ../../../secrets/password-hashes.yaml;
  passwordHashSecretName = "${user.username}-password-hash";
  apiTokenKeys = {
    atollion-github-cli-token = "codex/atollion_github_cli_token";
    context7-api-key = "codex/context7_api_key";
  };
  consumerSecretNames =
    builtins.attrNames apiTokenKeys
    ++ operatorKeyNames
    ++ [
      "github-ssh-key"
      "cluster-admin-ssh"
      "instawow-access-tokens"
    ];
  runtimeSecretSpecs = {
    home-assistant-midi-webhooks = {
      key = "home_midi/webhooks";
      sopsFile = ../../../secrets/home-assistant-midi.yaml;
    };
    home-assistant-presence-token = {
      key = "desktop_presence/token";
      sopsFile = ../../../secrets/home-assistant-presence.yaml;
    };
    homelab-routeros-ccr2004-login-password = {
      key = "routeros/ccr2004_login_password";
      sopsFile = routerosSecretsFile;
    };
    homelab-routeros-crs510-login-password = {
      key = "routeros/crs510_login_password";
      sopsFile = routerosSecretsFile;
    };
    homelab-routeros-ccr2004-wireguard-private-key = {
      key = "routeros/ccr2004_wireguard_private_key";
      sopsFile = routerosSecretsFile;
    };
    homelab-routeros-ccr2004-wireguard-parmigiano-preshared-key = {
      key = "routeros/ccr2004_wireguard_parmigiano_preshared_key";
      sopsFile = routerosSecretsFile;
    };
    homelab-routeros-ccr2004-mullvad-private-key = {
      key = "routeros/ccr2004_mullvad_private_key";
      sopsFile = routerosSecretsFile;
    };
  };
  runtimeSecretNames = builtins.attrNames runtimeSecretSpecs;

  mkConsumerSopsSecrets =
    permissions:
    lib.mapAttrs (_: key: permissions // { inherit key; }) apiTokenKeys
    // lib.genAttrs operatorKeyNames (
      key:
      permissions
      // {
        inherit key;
        sopsFile = ../../../secrets/operator-ssh.yaml;
      }
    )
    // {
      cluster-admin-ssh = permissions // {
        sopsFile = ../../../secrets/cluster-admin-ssh.sops;
        format = "binary";
      };
      github-ssh-key = permissions // {
        sopsFile = githubSshKeyFile;
        format = "binary";
      };
      instawow-access-tokens = permissions // {
        sopsFile = ../../../secrets/instawow.json;
        format = "binary";
      };
    };

  mkRuntimeSopsSecrets =
    permissions: lib.mapAttrs (_: specification: permissions // specification) runtimeSecretSpecs;

  mkSecretMcpLauncher =
    {
      name,
      package,
      pkgs,
      secretPath,
      variable,
    }:
    pkgs.writeShellApplication {
      name = "${name}-with-secret";
      text = ''
        readonly secret_file=${lib.escapeShellArg secretPath}

        if [ ! -r "$secret_file" ]; then
          printf '${name}: required secret is not readable: %s\n' "$secret_file" >&2
          exit 1
        fi

        secret_value="$(< "$secret_file")"
        if [ -z "$secret_value" ]; then
          printf '${name}: required secret is empty: %s\n' "$secret_file" >&2
          exit 1
        fi
        export ${variable}="$secret_value"
        unset secret_value

        exec ${lib.getExe package} "$@"
      '';
    };

  mkSecretConsumers =
    {
      secretPaths,
      sshConfigPath,
    }:
    {
      config,
      lib,
      pkgs,
      ...
    }:
    let
      allowedSignersFile = "${config.home.homeDirectory}/.ssh/allowed_signers";
      githubPublicKey = user.accounts.github.sshPublicKey;
      githubKnownHosts = pkgs.writeText "github-known-hosts" ''
        github.com ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOMqqnkVzrm0SdG6UOoqKLsabgH5C9okWi0dh2l9GKJl
      '';
      mkManagedHostSshSettings =
        {
          hostName,
          username,
        }:
        {
          HostName = hostName;
          User = username;
          IdentityAgent = "none";
          IdentitiesOnly = true;
          StrictHostKeyChecking = "yes";
        };
      managedHostSshSettings =
        lib.mapAttrs' (
          name: host:
          lib.nameValuePair "${name} ${host.management}" (
            mkManagedHostSshSettings {
              hostName = host.management;
              inherit (user) username;
            }
            // {
              KexAlgorithms = "mlkem768x25519-sha256";
              HostKeyAlgorithms = "ssh-mldsa44-ed25519";
              PubkeyAcceptedAlgorithms = "ssh-mldsa44-ed25519";
              IdentityFile = secretPaths.cluster-admin-ssh;
            }
          )
        ) homelabHosts
        // {
          "burrata 10.21.90.8 burrata.mgmt.cloud.fahrican.com" =
            (mkManagedHostSshSettings {
              hostName = "10.21.90.8";
              username = "root";
            })
            // {
              IdentityFile = secretPaths.pikvm-login;
              KexAlgorithms = "mlkem768x25519-sha256";
              HostKeyAlgorithms = "ssh-mldsa44-ed25519";
              PubkeyAcceptedAlgorithms = "ssh-mldsa44-ed25519";
            };
          "unifi 10.21.40.127" =
            (mkManagedHostSshSettings {
              hostName = "10.21.40.127";
              username = "ubuntu";
            })
            // {
              IdentityFile = secretPaths.unifi-login;
              KexAlgorithms = "sntrup761x25519-sha512@openssh.com";
              HostKeyAlgorithms = "ssh-ed25519";
              PubkeyAcceptedAlgorithms = "ssh-ed25519";
            };
        };
      context7McpLauncher = mkSecretMcpLauncher {
        name = "context7-mcp";
        package = pkgs.context7-mcp;
        inherit pkgs;
        secretPath = secretPaths.context7-api-key;
        variable = "CONTEXT7_API_KEY";
      };
      atollionGithubCli = pkgs.writeShellApplication {
        name = "gh";
        text = ''
          readonly atollion_repository=funforgiven/atollion
          atollion_workspace="$(${lib.getExe' pkgs.coreutils "realpath"} --canonicalize-missing ${lib.escapeShellArg atollionWorkspace})"
          readonly atollion_workspace

          case "''${1:-}" in
            --help|-h|help|--version|version|completion|__complete*)
              exec ${lib.getExe pkgs.gh} "$@"
              ;;
            auth)
              printf 'gh: authentication commands are disabled for the Atollion-scoped credential.\n' >&2
              exit 1
              ;;
          esac

          session_directory="$(${lib.getExe' pkgs.coreutils "realpath"} --canonicalize-existing .)"
          readonly session_directory
          repository_root="$(${lib.getExe pkgs.git} -C "$session_directory" rev-parse --show-toplevel 2>/dev/null)" || {
            printf 'gh: run this repository-scoped command inside %s.\n' "$atollion_workspace" >&2
            exit 1
          }
          repository_root="$(${lib.getExe' pkgs.coreutils "realpath"} --canonicalize-existing "$repository_root")"
          readonly repository_root

          if [[ "$repository_root" != "$atollion_workspace" ]]; then
            printf 'gh: the managed credential is restricted to %s.\n' "$atollion_workspace" >&2
            exit 1
          fi

          readonly secret_file=${lib.escapeShellArg secretPaths.atollion-github-cli-token}
          if [[ ! -r "$secret_file" ]]; then
            printf 'gh: required Atollion token is not readable: %s\n' "$secret_file" >&2
            exit 1
          fi

          token="$(< "$secret_file")"
          if [[ "$token" != github_pat_* ]]; then
            unset token
            printf 'gh: the Atollion credential must be a configured fine-grained GitHub token.\n' >&2
            exit 1
          fi

          unset GITHUB_TOKEN GH_ENTERPRISE_TOKEN GITHUB_ENTERPRISE_TOKEN GH_DEBUG
          export GH_TOKEN="$token"
          export GH_HOST=github.com
          export GH_REPO="$atollion_repository"
          export GH_PROMPT_DISABLED=1
          unset token

          exec ${lib.getExe pkgs.gh} "$@"
        '';
      };
    in
    {
      config = {
        xdg.configFile."instawow/config.access_tokens.json".source =
          config.lib.file.mkOutOfStoreSymlink secretPaths.instawow-access-tokens;

        home.file = {
          ".ssh/config".source = lib.mkForce (config.lib.file.mkOutOfStoreSymlink sshConfigPath);
          ".ssh/allowed_signers".text = ''
            ${config.programs.git.settings.user.email} ${lib.removeSuffix "\n" (builtins.readFile ../../../secrets/git-signing.pub)}
            ${config.programs.git.settings.user.email} ${lib.removeSuffix "\n" (builtins.readFile ../../../secrets/github-ssh-key.pub)}
            ${config.programs.git.settings.user.email} ${historicalSigningPublicKey}
          '';
          ".ssh/github_ed25519.pub".text = "${githubPublicKey}\n";
        };

        programs = {
          codex.enableMcpIntegration = true;

          gh.package = atollionGithubCli;

          git = {
            signing = {
              format = "ssh";
              key = secretPaths.git-signing;
              signByDefault = true;
            };
            settings.gpg.ssh.allowedSignersFile = allowedSignersFile;
          };

          mcp = {
            enable = true;
            servers = {
              context7 = {
                command = lib.getExe context7McpLauncher;
                startup_timeout_sec = 20;
                tool_timeout_sec = 60;
                default_tools_approval_mode = "auto";
              };
            };
          };

          ssh = {
            enable = true;
            enableDefaultConfig = false;
            settings = {
              "github.com" = {
                HostName = "github.com";
                User = "git";
                IdentityAgent = "none";
                IdentitiesOnly = true;
                IdentityFile = secretPaths.github-login;
                KexAlgorithms = "mlkem768x25519-sha256";
                HostKeyAlgorithms = "ssh-ed25519";
                StrictHostKeyChecking = "yes";
                UserKnownHostsFile = "${githubKnownHosts}";
                GlobalKnownHostsFile = "/dev/null";
                UpdateHostKeys = "no";
              };
              "*".IdentityAgent = "none";
            }
            // managedHostSshSettings;
          };
        };
      };
    };
in
{
  perSystem =
    { pkgs, ... }:
    {
      packages = {
        inherit (pkgs) age sops ssh-to-age;
      };
    };

  nixos.modules.funforgiven-secrets.imports = [
    inputs.sops-nix.nixosModules.sops
    (
      { config, lib, ... }:
      let
        deployedSecretPaths = lib.genAttrs consumerSecretNames (name: config.sops.secrets.${name}.path);
        githubSshConfig = config.sops.templates."github-ssh-config";
        passwordHashSecret = config.sops.secrets.${passwordHashSecretName};
        secretPermissions = {
          owner = config.users.users.${user.username}.name;
          group = config.users.users.${user.username}.group;
          mode = "0400";
        };
      in
      {
        assertions = [
          {
            assertion =
              passwordHashSecret.neededForUsers
              && passwordHashSecret.path == "/run/secrets-for-users/${passwordHashSecretName}"
              && passwordHashSecret.key == "users/${user.username}/password_hash"
              && passwordHashSecret.mode == "0400"
              && passwordHashSecret.uid == 0
              && passwordHashSecret.gid == 0;
            message = "The account password hash must be an early, root-owned sops-nix user secret.";
          }
          {
            assertion = config.users.users.${user.username}.hashedPasswordFile == passwordHashSecret.path;
            message = "The user account must read its password hash from the sops-nix secret.";
          }
          {
            assertion =
              githubSshConfig.owner == secretPermissions.owner
              && githubSshConfig.group == secretPermissions.group
              && githubSshConfig.mode == "0600";
            message = "The OpenSSH client config must be rendered as a private user-owned file.";
          }
          {
            assertion = lib.all (
              name:
              let
                secret = config.sops.secrets.${name};
                specification = runtimeSecretSpecs.${name};
              in
              secret.owner == secretPermissions.owner
              && secret.group == secretPermissions.group
              && secret.mode == secretPermissions.mode
              && secret.path == "/run/secrets/${name}"
              && secret.sopsFile == specification.sopsFile
              && secret.key == specification.key
            ) runtimeSecretNames;
            message = "Infrastructure secrets must use their declared SOPS file and key and be readable only by the user.";
          }
        ];

        sops = {
          defaultSopsFile = apiTokensFile;
          defaultSopsFormat = "yaml";
          age.keyFile = "/var/lib/sops-nix/age-pq.txt";
          age.sshKeyPaths = [ ];
          secrets =
            mkConsumerSopsSecrets secretPermissions
            // mkRuntimeSopsSecrets secretPermissions
            // {
              "${passwordHashSecretName}" = {
                sopsFile = passwordHashesFile;
                key = "users/${user.username}/password_hash";
                neededForUsers = true;
                mode = "0400";
              };
            };
          templates."github-ssh-config" = secretPermissions // {
            content = config.home-manager.users.${user.username}.home.file.".ssh/config".text;
            mode = "0600";
          };
        };

        home-manager.users.${user.username}.imports = [
          (mkSecretConsumers {
            secretPaths = deployedSecretPaths;
            sshConfigPath = githubSshConfig.path;
          })
        ];

        programs.ssh.systemd-ssh-proxy.enable = false;
        users.users.${user.username}.hashedPasswordFile =
          config.sops.secrets.${passwordHashSecretName}.path;
      }
    )
  ];

  homeManager.standaloneModules.funforgiven-secrets.imports = [
    inputs.sops-nix.homeManagerModules.sops
    (
      { config, lib, ... }:
      let
        deployedSecretPaths = lib.genAttrs consumerSecretNames (name: config.sops.secrets.${name}.path);
        githubSshConfig = config.sops.templates."github-ssh-config";
      in
      {
        imports = [
          (mkSecretConsumers {
            secretPaths = deployedSecretPaths;
            sshConfigPath = githubSshConfig.path;
          })
        ];

        sops = {
          age.keyFile = "${config.xdg.configHome}/sops/age/recovery-pq.txt";
          defaultSopsFile = apiTokensFile;
          defaultSopsFormat = "yaml";
          secrets = mkConsumerSopsSecrets { mode = "0400"; };
          templates."github-ssh-config" = {
            content = config.home.file.".ssh/config".text;
            mode = "0600";
          };
        };
      }
    )
  ];
}
