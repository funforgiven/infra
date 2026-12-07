{ config, lib, ... }:
{
  perSystem =
    { pkgs, system, ... }:
    {
      checks = lib.mkIf (system == config.dendritic.hosts.workstation.system) {
        clipboard-controller =
          pkgs.runCommandLocal "clipboard-controller-tests"
            {
              nativeBuildInputs = [ pkgs.python3 ];
            }
            ''
              export PYTHONDONTWRITEBYTECODE=1
              python -m unittest discover -s ${./.} -v
              touch "$out"
            '';
      };
    };
}
