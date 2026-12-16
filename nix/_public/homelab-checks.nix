{ lib, ... }:
{
  perSystem =
    { pkgs, ... }:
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
          ../hosts/mail-gcp
        ];
      };
      python = pkgs.python3.withPackages (ps: [
        ps.ansible
        ps.ansible-core
        ps.jsonpatch
        ps.jsonschema
        ps.pyyaml
        ps.requests
      ]);
      check =
        name: nativeBuildInputs: test:
        pkgs.runCommandLocal "homelab-${name}" { inherit nativeBuildInputs; } ''
          cd ${source}
          export ANSIBLE_HOME="$TMPDIR/ansible-home"
          export ANSIBLE_LOCAL_TEMP="$TMPDIR/ansible-local"
          export PYTHONPYCACHEPREFIX="$TMPDIR/pycache"
          ${test}
          touch "$out"
        '';
      manifests = check "manifests" [
        python
        pkgs.kubeconform
        pkgs.kustomize
      ] "python ops/validation/validate.py";
      tests =
        check "python"
          [
            python
            pkgs.kustomize
            pkgs.prometheus.cli
            pkgs.util-linux
            pkgs.jq
            pkgs.curl
            pkgs.openssl
          ]
          ''
            python -m compileall -q ops network cluster machines nix/hosts/mail-gcp
            for folder in ops/validation nix/hosts/mail-gcp network cluster/apps/{valheim,home-automation,unifi}; do
              python -m unittest discover -s "$folder/tests"
            done
          '';
      format = check "tofu-format" [ pkgs.opentofu ] "tofu fmt -check -recursive tofu";
      ansible = check "routeros-syntax" [ python ] ''
        cd network
        ansible-inventory --graph >/dev/null
        ansible-playbook --syntax-check reconcile-routeros.yaml
      '';
      shell =
        check "shell"
          [
            pkgs.findutils
            pkgs.shellcheck
          ]
          ''
            find ops network tofu cluster machines -type f -name '*.sh' -print0 | xargs -0 -r shellcheck
          '';
    in
    {
      checks = {
        homelab-manifests = manifests;
        homelab-python = tests;
        homelab-tofu-format = format;
        homelab-routeros-syntax = ansible;
        homelab-shell = shell;
        homelab-configuration = pkgs.linkFarm "homelab-configuration" {
          inherit manifests shell;
          python = tests;
          tofu = format;
          network = ansible;
        };
      };
    };
}
