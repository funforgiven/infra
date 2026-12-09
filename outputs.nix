inputs:
let
  platformModule = inputs.import-tree ./nix;
  evaluation = inputs.flake-parts.lib.evalFlakeModule { inherit inputs; } {
    imports = [
      platformModule
      ./nix/_public/hosts.nix
      ./nix/_public/checks.nix
      ./nix/_public/homelab-checks.nix
      ./nix/_public/secret-scanning.nix
      ./nix/_public/flake-file.nix
      ./nix/_public/readme.nix
      ./nix/_public/agents.nix
      ./nix/_public/license.nix
      ./nix/_public/third-party-notices.nix
      ./nix/_public/git-ignore.nix
      {
        flake.flakeModules.default = platformModule;
      }
    ];
  };
in
evaluation.config.processedFlake
