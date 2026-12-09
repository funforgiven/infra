{ inputs, ... }:
{
  imports = [ "${inputs.git-hooks}/flake-module.nix" ];

  perSystem =
    { config, ... }:
    {
      pre-commit.check.enable = false;
      repository.devShell.shellHook = config.pre-commit.installationScript;
    };
}
