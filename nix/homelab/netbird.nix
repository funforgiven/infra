_: {
  perSystem =
    { pkgs, ... }:
    let
      python = pkgs.python3.withPackages (ps: [ ps.pyyaml ]);
      source = ../../cluster/apps/netbird/scripts;
      operations = ../../ops/tools;
    in
    {
      apps.netbird-admin = {
        meta.description = "Enroll homelab NetBird without printing credentials";
        program = "${
          pkgs.writeShellApplication {
            name = "netbird-admin";
            runtimeInputs = [
              pkgs.kubectl
              pkgs.sops
            ];
            text = ''
              export PYTHONPATH=${operations}
              exec ${python}/bin/python ${source}/admin.py "$@"
            '';
          }
        }/bin/netbird-admin";
      };
    };
}
