{ config, lib, ... }:
let
  homelab = config.dendritic.homelab;
  domainRegex = lib.replaceStrings [ "." ] [ "\\." ] homelab.domain;
in
{
  perSystem =
    { pkgs, ... }:
    let
      source = ../../cluster/apps/matrix/scripts;
      python = pkgs.python3.withPackages (ps: [
        ps.pyyaml
        ps.aiohttp
        (ps.matrix-nio.override { withVodozemac = true; })
      ]);
      accessPython = pkgs.python3.withPackages (ps: [
        ps.pyyaml
      ]);
      proxyConfig = pkgs.runCommand "matrix-proxy-config" { } ''
        mkdir -p "$out/etc"
        substitute ${source}/nginx.conf "$out/etc/matrix-nginx.conf" \
          --subst-var-by elementRoot ${pkgs.element-web} \
          --subst-var-by mimeTypes ${pkgs.nginx}/conf/mime.types \
          --subst-var-by clusterDomain ${lib.escapeShellArg homelab.domain} \
          --subst-var-by clusterDomainRegex ${lib.escapeShellArg domainRegex} \
          --subst-var-by managementGatewayIp ${lib.escapeShellArg homelab.managementGatewayIp}
      '';
      root = pkgs.runCommand "matrix-container-root" { } ''
        mkdir -p "$out/etc" "$out/tmp" "$out/var/lib/matrix"
        printf '%s\n' 'matrix:x:1000:1000:Matrix:/var/lib/matrix:/bin/false' > "$out/etc/passwd"
        printf '%s\n' 'matrix:x:1000:' > "$out/etc/group"
      '';
      image = pkgs.dockerTools.buildLayeredImage {
        name = "harbor.cloud.${homelab.domain}/matrix/runtime";
        tag = "1.0.0";
        contents = [
          python
          pkgs.matrix-synapse
          pkgs.matrix-authentication-service
          pkgs.postgresql_18
          pkgs.nginx
          pkgs.squid
          pkgs.cacert
          pkgs.coreutils
          pkgs.bash
          pkgs.curl
          pkgs.kubectl
          pkgs.element-web
          proxyConfig
          root
        ];
        fakeRootCommands = ''
          chmod 1777 tmp
          chown 1000:1000 var/lib/matrix
        '';
        config = {
          User = "1000:1000";
          Env = [
            "PATH=${pkgs.postgresql_18}/bin:/bin"
            "HOME=/var/lib/matrix"
            "PYTHONDONTWRITEBYTECODE=1"
            "SSL_CERT_FILE=/etc/ssl/certs/ca-bundle.crt"
          ];
          Cmd = [
            "python"
            "/scripts/relay.py"
          ];
        };
      };
    in
    {
      packages.matrix-runtime-image = image;
      packages.matrix-python = python;
      apps.matrix-admin = {
        meta.description = "Enroll and qualify the private Matrix service";
        program = "${
          pkgs.writeShellApplication {
            name = "matrix-admin";
            runtimeInputs = [
              pkgs.kubectl
              pkgs.sops
              pkgs.openssl
              pkgs.skopeo
              pkgs.gitMinimal
              pkgs.matrix-authentication-service
            ];
            text = ''
              export PYTHONPATH=${../../ops/tools}
              export MATRIX_MAS_PROVIDER_ID=${lib.escapeShellArg homelab.matrixMasProviderId}
              exec ${python}/bin/python ${source}/admin.py "$@"
            '';
          }
        }/bin/matrix-admin";
      };
      apps.matrix-access = {
        meta.description = "Run a command with an ephemeral homelab kubeconfig";
        program = "${
          pkgs.writeShellApplication {
            name = "matrix-access";
            runtimeInputs = [
              pkgs.openssh
              pkgs.kubectl
              accessPython
            ];
            text = ''
              export HOMELAB_INVENTORY=${homelab.clusterInventoryFile}
              ${lib.optionalString (
                homelab.sshHostKeysFile != null
              ) "export HOMELAB_HOST_KEYS=${homelab.sshHostKeysFile}"}
              exec ${accessPython}/bin/python ${source}/access.py "$@"
            '';
          }
        }/bin/matrix-access";
      };
      apps.matrix-qualify-local = {
        meta.description = "Test a disposable Matrix stack and encrypted recovery";
        program = "${
          pkgs.writeShellApplication {
            name = "matrix-qualify-local";
            runtimeInputs = [
              pkgs.postgresql_18
              pkgs.matrix-synapse
              pkgs.matrix-authentication-service
              pkgs.nginx
              pkgs.cacert
            ];
            text = ''
              export SSL_CERT_FILE=${pkgs.cacert}/etc/ssl/certs/ca-bundle.crt
              exec ${python}/bin/python ${../../cluster/apps/matrix/tests/integration.py}
            '';
          }
        }/bin/matrix-qualify-local";
      };
    };
}
