{ config, lib, ... }:
{
  perSystem =
    { pkgs, system, ... }:
    let
      source = ./.;
    in
    {
      checks =
        lib.mkIf (system == config.dendritic.hosts.${config.dendritic.workstationCheckHost}.system)
          {
            niri-chat-layout = pkgs.runCommandLocal "niri-chat-layout-check" { } ''
              ${lib.getExe pkgs.python3} ${source}/tests/chat-layout.test.py ${source}/chat-layout.py
              touch "$out"
            '';
          };
    };
}
