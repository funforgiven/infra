{ inputs, ... }:
{
  imports = [ inputs.flake-file.flakeModules.default ];

  flake-file = {
    description = "Host-agnostic homelab NixOS, Kubernetes, network, and application infrastructure";
    outputs = "inputs: import ./outputs.nix inputs";
    do-not-edit = "";

    nixConfig = {
      abort-on-warn = true;
      warn-dirty = false;
    };

    inputs = {
      nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";

      sops-nix = {
        url = "github:Mic92/sops-nix";
        inputs.nixpkgs.follows = "nixpkgs";
      };

      flake-file.url = "github:denful/flake-file";

      files = {
        url = "github:mightyiam/files";
        flake = false;
      };

      flake-parts = {
        url = "github:hercules-ci/flake-parts";
        inputs.nixpkgs-lib.follows = "nixpkgs";
      };

      git-hooks = {
        url = "github:cachix/git-hooks.nix";
        flake = false;
      };

      import-tree.url = "github:vic/import-tree";

      treefmt-nix = {
        url = "github:numtide/treefmt-nix";
        inputs.nixpkgs.follows = "nixpkgs";
      };

      home-manager = {
        url = "github:nix-community/home-manager";
        inputs.nixpkgs.follows = "nixpkgs";
      };

      dms = {
        url = "github:duxlabs-dev/dux-shell";
        inputs.nixpkgs.follows = "nixpkgs";
      };

      dux-greeter = {
        url = "github:duxlabs-dev/dux-greeter";
        inputs.nixpkgs.follows = "nixpkgs";
      };

      dux-edit = {
        url = "github:duxlabs-dev/dux-edit";
        inputs.nixpkgs.follows = "nixpkgs";
      };

      dux-files = {
        url = "github:duxlabs-dev/dux-files";
        inputs.nixpkgs.follows = "nixpkgs";
      };

      dsearch = {
        url = "github:duxlabs-dev/dux-search";
        inputs.nixpkgs.follows = "nixpkgs";
      };

      lian-li-linux = {
        url = "git+https://github.com/sgtaziz/lian-li-linux?submodules=1";
        inputs.nixpkgs.follows = "nixpkgs";
      };

      disko = {
        url = "github:nix-community/disko";
        inputs.nixpkgs.follows = "nixpkgs";
      };

      comin = {
        url = "github:nlewo/comin";
        inputs = {
          nixpkgs.follows = "nixpkgs";
          treefmt-nix.follows = "treefmt-nix";
        };
      };

      nixos-anywhere = {
        url = "git+https://github.com/nix-community/nixos-anywhere.git?rev=bad98b0685cf47eaeadcaf6787da8b51cf025693&shallow=1";
        inputs.disko.follows = "disko";
        inputs.nixpkgs.follows = "nixpkgs";
      };
    };
  };
}
