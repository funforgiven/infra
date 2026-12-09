{ config, lib, ... }:
{
  perSystem =
    { pkgs, system, ... }:
    let
      hostName = config.dendritic.workstationCheckHost;
      hostModel = config.dendritic.hosts.${hostName};
      userName = config.users.${hostModel.user}.username;
      homeConfig = config.flake.homeConfigurations."${userName}@${hostName}".config;
      materialPalette = homeConfig.dendritic.materialYou.generatedJson;
    in
    {
      checks = lib.mkIf (system == hostModel.system) {
        qt-theme-contract =
          pkgs.runCommandLocal "qt-theme-contract"
            {
              nativeBuildInputs = [ pkgs.nodejs ];
            }
            ''
              set -euo pipefail
              node ${./QtThemeContract.mjs} \
                ${materialPalette} \
                ${homeConfig.xdg.configFile."qt6ct/colors/MaterialYou.conf".source} \
                ${homeConfig.xdg.dataFile."color-schemes/MaterialYou.colors".source}
              touch "$out"
            '';
      };
    };
}
