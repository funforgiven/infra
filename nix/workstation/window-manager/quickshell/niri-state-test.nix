{ config, lib, ... }:
let
  hostSystem = config.dendritic.hosts.${config.dendritic.workstationCheckHost}.system;
in
{
  perSystem =
    { pkgs, system, ... }:
    let
      quickshellSource = lib.fileset.toSource {
        root = ./.;
        fileset = lib.fileset.difference ./. (lib.fileset.fileFilter (file: file.hasExt "nix") ./.);
      };
    in
    {
      checks = lib.mkIf (system == hostSystem) {
        quickshell-niri-state =
          pkgs.runCommand "quickshell-niri-state-test"
            {
              nativeBuildInputs = [ pkgs.nodejs ];
            }
            ''
              node --test ${quickshellSource}/tests/*.test.js
              touch "$out"
            '';
      };
    };
}
