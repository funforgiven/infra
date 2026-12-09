{ config, lib, ... }:
{
  perSystem =
    { pkgs, system, ... }:
    {
      checks =
        lib.mkIf (system == config.dendritic.hosts.${config.dendritic.workstationCheckHost}.system)
          {
            desk-presence-reader =
              pkgs.runCommandLocal "desk-presence-reader-tests"
                {
                  nativeBuildInputs = [ (pkgs.python3.withPackages (ps: [ ps.websocket-client ])) ];
                }
                ''
                  export PYTHONDONTWRITEBYTECODE=1
                  python -m unittest discover -s ${./.} -v
                  touch "$out"
                '';
          };
    };
}
