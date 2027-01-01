{ lib, ... }:
let
  antigravityHubVersion = "2.43.1";
  antigravityHubBuildId = "4643048328658944";
  antigravityHubSources = {
    x86_64-linux = {
      platform = "linux-x64";
      hash = "sha256-Ku1ZvFvoxQ32s7dQC6ebhz3M132AhgbofOVPGXHM5Eo=";
    };
    aarch64-linux = {
      platform = "linux-arm";
      hash = "sha256-eKc2d2F0IJxHzAALUk4K32m/PrV3F4YwpYrc/BcL0xE=";
    };
    aarch64-darwin = {
      platform = "darwin-arm";
      hash = "sha256-GwtFKR9wz7gn5NJEfsiLRNScUqng4gr5UI6i7aMp52U=";
    };
  };

  antigravityCliSources = {
    version = "1.6.4";
    platforms = {
      aarch64-darwin.libSystem = {
        hash = "sha512-4lD9+7cgNJnmbxUWZoN4pCaVzkUAgIz8K+1XFXnA9WfWb9eRjGB4ICFoVkLPSsHMs3H4eF5bPGm26pe2tDwx6Q==";
        url = "https://storage.googleapis.com/antigravity-public/antigravity-cli/1.6.4-4620199824064512/darwin-arm/cli_mac_arm64.tar.gz";
      };
      aarch64-linux.glibc = {
        hash = "sha512-TMymTdfriq/MBRM1D01/O0bHHCpxdR7KMpoMSStMWf5ifZ50F4bcug+wLHAUN0c5LrE4BXPOBilpCGiv7kCSZQ==";
        url = "https://storage.googleapis.com/antigravity-public/antigravity-cli/1.6.4-4620199824064512/linux-arm/cli_linux_arm64.tar.gz";
      };
      x86_64-linux.glibc = {
        hash = "sha512-7FhEwxMM14uczbEOyb9vbslgkztMw+/nwjxqgLRjVZHSpLPMnY4lxa/gtgrd3KNFLL6mcRK63kLwkkCtXh0ycg==";
        url = "https://storage.googleapis.com/antigravity-public/antigravity-cli/1.6.4-4620199824064512/linux-x64/cli_linux_x64.tar.gz";
      };
    };
  };
in
{
  dendritic.nixpkgs = {
    allowUnfreePackages = [
      "antigravity-cli"
      "antigravity-hub"
    ];

    overlays = [
      (final: prev: {
        antigravity-hub =
          if lib.versionOlder prev.antigravity-hub.version antigravityHubVersion then
            prev.antigravity-hub.overrideAttrs (
              finalAttrs: prevAttrs:
              let
                source =
                  antigravityHubSources.${prev.stdenv.hostPlatform.system}
                    or (throw "Unsupported system: ${prev.stdenv.hostPlatform.system}");
                ext = if prev.stdenv.hostPlatform.isDarwin then "zip" else "tar.gz";
              in
              {
                version = antigravityHubVersion;
                src = final.fetchurl {
                  url = "https://storage.googleapis.com/antigravity-public/antigravity-hub/${finalAttrs.version}-${finalAttrs.passthru.buildId}/${source.platform}/Antigravity.${ext}";
                  inherit (source) hash;
                };
                postFixup =
                  if prev.stdenv.hostPlatform.isLinux then
                    builtins.replaceStrings
                      [ "$out/share/antigravity/antigravity" ]
                      [ "$out/share/antigravity/antigravity-app" ]
                      prevAttrs.postFixup
                  else
                    prevAttrs.postFixup;
                passthru = prevAttrs.passthru // {
                  buildId = antigravityHubBuildId;
                };
              }
            )
          else
            prev.antigravity-hub;

        antigravity-cli =
          if lib.versionOlder prev.antigravity-cli.version antigravityCliSources.version then
            prev.antigravity-cli.overrideAttrs (
              _finalAttrs: prevAttrs: {
                passthru = prevAttrs.passthru // {
                  sources = antigravityCliSources;
                };
              }
            )
          else
            prev.antigravity-cli;
      })
    ];
  };

  perSystem =
    { pkgs, ... }:
    {
      packages =
        lib.optionalAttrs (lib.meta.availableOn pkgs.stdenv.hostPlatform pkgs.antigravity-hub) {
          inherit (pkgs) antigravity-hub;
        }
        // lib.optionalAttrs (lib.meta.availableOn pkgs.stdenv.hostPlatform pkgs.antigravity-cli) {
          inherit (pkgs) antigravity-cli;
        };
    };

  home.gui =
    { pkgs, ... }:
    {
      home.packages = [ pkgs.antigravity-hub ];
    };

  home.base =
    { config, ... }:
    {
      programs.antigravity-cli = {
        enable = true;
        mutableSettings = true;
        # Antigravity's Linux sandbox (sbox) only mounts standard FHS paths by
        # default, so exec /proc/self/exe fails on NixOS because PT_INTERP and
        # PATH binaries resolve into /nix/store. Granting read_file mounts
        # these NixOS paths read-only inside the sandbox.
        permissions.allow = [
          "read_file(/nix/store)"
          "read_file(/nix/var/nix/profiles)"
          "read_file(/run/current-system)"
          "read_file(/etc/static)"
          "read_file(/etc/profiles/per-user/${config.home.username})"
          "read_file(/etc/nix)"
          "read_file(${config.home.homeDirectory}/.nix-profile)"
          "read_file(${config.home.homeDirectory}/.local/state/nix/profiles)"
        ];
      };
    };
}
