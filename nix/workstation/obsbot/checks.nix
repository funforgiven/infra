{ config, lib, ... }:
{
  perSystem =
    { pkgs, system, ... }:
    {
      checks =
        lib.mkIf (system == config.dendritic.hosts.${config.dendritic.workstationCheckHost}.system)
          {
            obsbot-controller =
              pkgs.runCommandLocal "obsbot-controller-tests"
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
