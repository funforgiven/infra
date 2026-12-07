_: {
  home.base =
    { config, ... }:
    {
      programs.fish.shellAliases = {
        rebuild = "sudo nixos-rebuild switch --flake ${config.home.homeDirectory}/dev/infra";
      };
    };
}
