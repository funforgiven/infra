{
  config,
  lib,
  pkgs,
  ...
}:
let
  name = config.networking.hostName;
  regions = {
    taleggio = "jp";
    asiago = "us";
  };
  archive = pkgs.fetchurl {
    url = "https://github.com/mullvad/wgephemeralpeer/releases/download/v1.0.6/mullvad-upgrade-tunnel_v1.0.6_linux_amd64.zip";
    sha256 = "d042d986b673c6f2b9b48b5947f0da619e30f60b78874c26b3daec880735ed95";
  };
  upgrade = pkgs.runCommand "mullvad-upgrade-tunnel-1.0.6" { nativeBuildInputs = [ pkgs.unzip ]; } ''
    mkdir -p "$out/bin"
    unzip -p ${archive} mullvad-upgrade-tunnel > "$out/bin/mullvad-upgrade-tunnel"
    echo "c9be217c189104d62fadd0e90f1d2531d8b1d79043c6fe63009067ce75654220  $out/bin/mullvad-upgrade-tunnel" | sha256sum -c -
    chmod 0555 "$out/bin/mullvad-upgrade-tunnel"
  '';
  gateway = pkgs.writeShellApplication {
    name = "mullvad-gateway";
    runtimeInputs = with pkgs; [
      iproute2
      wireguard-tools
      nftables
      procps
      curl
      systemd
      upgrade
    ];
    text = ''
      exec ${pkgs.python3}/bin/python3 ${./mullvad-gateway.py} "$@"
    '';
  };
in
{
  config = lib.mkIf (builtins.hasAttr name regions) {
    sops.secrets.mullvad-gateway-profile = {
      sopsFile = ./. + "/${name}.sops.yaml";
      key = "mullvad_gateway_wireguard_config";
      mode = "0400";
    };
    system.build.mullvad-gateway = gateway;
    systemd.services.mullvad-gateway = {
      description = "Mullvad quantum-resistant gateway with an isolated routed canary";
      after = [ "network-online.target" ];
      wants = [ "network-online.target" ];
      # This staged service starts only when an administrator explicitly requests it.
      serviceConfig = {
        Type = "notify";
        NotifyAccess = "all";
        LoadCredential = "profile:${config.sops.secrets.mullvad-gateway-profile.path}";
        ExecStart = "${gateway}/bin/mullvad-gateway --region ${regions.${name}}";
        TemporaryFileSystem = "/run/netns";
        TimeoutStartSec = "4min";
        Restart = "on-failure";
        RestartSec = "30s";
        UMask = "0077";
      };
    };
  };
}
