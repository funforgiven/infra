_: {
  home.gui =
    { lib, ... }:
    {
      options.dendritic.wineLauncherIcons = lib.mkOption {
        type = lib.types.attrsOf (lib.types.nonEmptyListOf lib.types.str);
        default = { };
        description = "Installed Windows executables in preference order, keyed by launcher desktop ID.";
      };
    };

  dendritic.nixpkgs.allowUnfreePackages = [
    "steam"
    "steam-original"
    "steam-run"
    "steam-unwrapped"
  ];

  nixos.modules.gaming.imports = [
    {
      programs = {
        steam = {
          enable = true;
          extest.enable = true;
          localNetworkGameTransfers.openFirewall = true;
          protontricks.enable = true;
        };

        gamescope = {
          enable = true;
        };
      };
    }
  ];
}
