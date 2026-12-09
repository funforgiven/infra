_: {
  dendritic.nixpkgs.allowUnfreePackages = [
    "antigravity-cli"
    "antigravity-hub"
  ];

  home.gui =
    { pkgs, ... }:
    {
      home.packages = [ pkgs.antigravity-hub ];
    };

  home.base = {
    programs.antigravity-cli = {
      enable = true;
      mutableSettings = true;
    };
  };
}
