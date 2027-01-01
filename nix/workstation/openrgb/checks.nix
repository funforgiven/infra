{ config, lib, ... }:
{
  perSystem =
    { pkgs, system, ... }:
    {
      checks =
        lib.mkIf (system == config.dendritic.hosts.${config.dendritic.workstationCheckHost}.system)
          {
            openrgb-dms-sync =
              pkgs.runCommandLocal "openrgb-dms-sync-tests"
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
