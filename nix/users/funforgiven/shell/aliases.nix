_: {
  home.base =
    { config, ... }:
    {
      programs.fish.shellAliases = {
        rebuild = "nixos-rebuild switch --sudo --accept-flake-config --flake ${config.home.homeDirectory}/dev/infra";
      };
    };
}
