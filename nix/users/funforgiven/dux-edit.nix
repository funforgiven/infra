{ inputs, ... }:
{
  nixos.modules.dux-edit =
    { config, lib, ... }:
    {
      imports = [ inputs.dux-edit.nixosModules.dux-edit ];

      programs.dux-edit.enable = true;

      environment.variables = {
        EDITOR = "${lib.getExe config.programs.dux-edit.package} -n";
        VISUAL = "${lib.getExe config.programs.dux-edit.package} -n";
      };

      programs.nano.enable = false;
    };

  home.gui = {
    imports = [ inputs.dux-edit.homeModules.dux-edit ];

    programs.dux-edit.enable = true;
  };
}
