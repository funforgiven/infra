{ lib, ... }:
{
  perSystem =
    { pkgs, self', ... }:
    let
      source = lib.fileset.toSource {
        root = ../..;
        fileset = lib.fileset.unions [
          ../../cluster
          ../../machines
          ../../network
          ../../ops
          ../../tofu
          ../hosts/cluster
        ];
      };
      python = pkgs.python3.withPackages (ps: [
        ps.ansible
        ps.ansible-core
        ps.boto3
        ps.jsonpatch
        ps.jsonschema
        (ps.matrix-nio.override { withVodozemac = true; })
        ps.pyyaml
        ps.requests
      ]);
      prepare = ''
        cp -R ${source}/cluster ./cluster
        cp -R ${source}/machines ./machines
        cp -R ${source}/network ./network
        cp -R ${source}/ops ./ops
        cp -R ${source}/tofu ./tofu
        mkdir -p ./nix/hosts
        cp -R ${source}/nix/hosts/cluster ./nix/hosts/cluster
        chmod -R u+w cluster machines network ops tofu nix
        export ANSIBLE_HOME="$TMPDIR/ansible-home"
        export ANSIBLE_LOCAL_TEMP="$TMPDIR/ansible-local"
        export PYTHONPYCACHEPREFIX="$TMPDIR/pycache"
        mkdir -p "$ANSIBLE_HOME" "$ANSIBLE_LOCAL_TEMP"
      '';
      manifests =
        pkgs.runCommandLocal "homelab-manifests"
          {
            nativeBuildInputs = [
              python
              pkgs.kustomize
            ];
          }
          (
            prepare
            + ''
              python ops/validation/validate.py
              touch "$out"
            ''
          );
      tests =
        pkgs.runCommandLocal "homelab-python"
          {
            nativeBuildInputs = [
              python
              pkgs.prometheus.cli
              pkgs.util-linux
              pkgs.jq
              pkgs.curl
              pkgs.openssl
            ];
          }
          (
            prepare
            + ''
              python -m compileall -q ops network cluster machines
              for folder in \
                ops/validation \
                ops/tools \
                machines/mail-gcp \
                network \
                cluster/apps/valheim \
                cluster/apps/home-automation \
                cluster/apps/legion-party \
                cluster/apps/unifi \
                cluster/apps/netbird \
                cluster/apps/matrix; do
                python -m unittest discover -s "$folder/tests" -p 'test_*.py'
              done
              touch "$out"
            ''
          );
      format = pkgs.runCommandLocal "homelab-tofu-format" { nativeBuildInputs = [ pkgs.opentofu ]; } ''
        tofu fmt -check -recursive ${source}/tofu
        touch "$out"
      '';
      ansible = pkgs.runCommandLocal "homelab-routeros-syntax" { nativeBuildInputs = [ python ]; } (
        prepare
        + ''
          cd network
          ansible-inventory --graph >/dev/null
          ansible-playbook --syntax-check reconcile-routeros.yaml
          touch "$out"
        ''
      );
      shell =
        pkgs.runCommandLocal "homelab-shell"
          {
            nativeBuildInputs = [
              pkgs.findutils
              pkgs.shellcheck
            ];
          }
          ''
            find ${source}/ops ${source}/network ${source}/tofu ${source}/cluster ${source}/machines -type f -name '*.sh' -print0 | xargs -0 -r shellcheck
            touch "$out"
          '';
    in
    {
      checks = {
        homelab-manifests = manifests;
        homelab-python = tests;
        homelab-tofu-format = format;
        homelab-routeros-syntax = ansible;
        homelab-shell = shell;
        homelab-configuration = pkgs.linkFarm "homelab-configuration" [
          {
            name = "manifests";
            path = manifests;
          }
          {
            name = "python";
            path = tests;
          }
          {
            name = "tofu";
            path = format;
          }
          {
            name = "network";
            path = ansible;
          }
          {
            name = "shell";
            path = shell;
          }
          {
            name = "activation";
            path = self'.checks.services-activation-contract;
          }
        ];
      };
    };
}
