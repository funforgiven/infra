{ pkgs }:
let
  cloudSqlProxy = pkgs.stdenvNoCC.mkDerivation rec {
    pname = "cloud-sql-proxy";
    version = "2.28.0";
    src = pkgs.fetchurl {
      url = "https://storage.googleapis.com/cloud-sql-connectors/cloud-sql-proxy/v${version}/cloud-sql-proxy.linux.amd64";
      sha256 = "c01a2dc25c5ec6441fb05fe2d23e51e5290b3c06cc56f5e9c749806f335bd82e";
    };
    dontUnpack = true;
    installPhase = ''
      install -Dm0755 "$src" "$out/bin/cloud-sql-proxy"
    '';
  };

  stalwart = pkgs.stdenvNoCC.mkDerivation rec {
    pname = "stalwart";
    version = "0.16.24";
    src = pkgs.fetchurl {
      url = "https://github.com/stalwartlabs/stalwart/releases/download/v${version}/stalwart-x86_64-unknown-linux-musl.tar.gz";
      sha256 = "00464cd689941c2988ca832ad791fd829efe4edd17422013d1077006d6aee4b4";
    };
    sourceRoot = ".";
    installPhase = ''
      bin=$(find . -type f -name stalwart -print -quit)
      test -n "$bin"
      install -Dm0755 "$bin" "$out/bin/stalwart"
    '';
  };

  stalwartCli = pkgs.stdenvNoCC.mkDerivation rec {
    pname = "stalwart-cli";
    version = "1.0.13";
    src = pkgs.fetchurl {
      url = "https://github.com/stalwartlabs/cli/releases/download/v${version}/stalwart-cli-x86_64-unknown-linux-musl.tar.xz";
      sha256 = "689644a491c298b4916714a93a2a249ee2ea70f2f2c054991658c3e8f0f27c13";
    };
    sourceRoot = ".";
    installPhase = ''
      bin=$(find . -type f -name stalwart-cli -print -quit)
      test -n "$bin"
      install -Dm0755 "$bin" "$out/bin/stalwart-cli"
    '';
  };

  vandelay = pkgs.stdenvNoCC.mkDerivation rec {
    pname = "vandelay";
    version = "1.0.12";
    src = pkgs.fetchurl {
      url = "https://github.com/stalwartlabs/vandelay/releases/download/v${version}/vandelay-x86_64-unknown-linux-musl.tar.gz";
      sha256 = "993b1cc13c7f7d9467dcded6c8131786987ac9c3ec468d2d835194c1e120d970";
    };
    sourceRoot = ".";
    installPhase = ''
      bin=$(find . -type f -name vandelay -print -quit)
      test -n "$bin"
      install -Dm0755 "$bin" "$out/bin/vandelay"
    '';
  };

  mailConfigure = pkgs.writeShellApplication {
    name = "mail-configure";
    runtimeInputs = [
      pkgs.curl
      pkgs.postgresql_17
      pkgs.python3
      stalwart
      stalwartCli
    ];
    text = ''
      exec python3 ${./configure.py} "$@"
    '';
  };

  mailOperations = pkgs.writeShellApplication {
    name = "mail-operations";
    runtimeInputs = [
      pkgs.postgresql_17
      pkgs.python3
      pkgs.restic
      pkgs.systemd
      stalwartCli
      vandelay
    ];
    text = ''
      exec python3 ${./operations.py} "$@"
    '';
  };
in
{
  inherit
    cloudSqlProxy
    mailConfigure
    mailOperations
    stalwart
    stalwartCli
    vandelay
    ;
}
