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

  home.base =
    { lib, pkgs, ... }:
    {
      programs.antigravity-cli = {
        enable = true;
        mutableSettings = true;
        mcpServers.playwright = {
          command = lib.getExe pkgs.playwright-mcp;
          args = [
            "--headless"
            "--isolated"
          ];
        };
      };
    };
}
