{ inputs, ... }:
{
  perSystem =
    { pkgs, ... }:
    let
      python = pkgs.python3.withPackages (pythonPackages: [ pythonPackages.pyyaml ]);
      runtimeContract = pkgs.writeShellApplication {
        name = "runtime-contract";
        runtimeInputs = [ pkgs.gitMinimal ];
        text = ''
          exec ${python}/bin/python ${../../ops/activation/runtime_contract.py} "$@"
        '';
      };
      sopsCredential = pkgs.writeShellApplication {
        name = "sops-credential";
        runtimeInputs = [ pkgs.sops ];
        text = ''
          exec ${python}/bin/python ${../../ops/activation/sops_credentials.py} "$@"
        '';
      };
      enrollServicesCredential = pkgs.writeShellApplication {
        name = "enroll-services-credential";
        runtimeInputs = [
          pkgs.coreutils
          pkgs.gitMinimal
          pkgs.ripgrep
          pkgs.sops
          runtimeContract
          sopsCredential
        ];
        text = builtins.readFile ../../ops/activation/enroll-services-credential.sh;
      };
      generateServicesCredential = pkgs.writeShellApplication {
        name = "generate-services-credential";
        runtimeInputs = [
          pkgs.coreutils
          pkgs.gitMinimal
          pkgs.openssl
          pkgs.ripgrep
          pkgs.sops
          runtimeContract
          sopsCredential
        ];
        text = builtins.readFile ../../ops/activation/generate-services-credential.sh;
      };
      enrollServiceHostSecrets = pkgs.writeShellApplication {
        name = "enroll-service-host-secrets";
        runtimeInputs = [
          pkgs.coreutils
          pkgs.gitMinimal
          pkgs.openssh
          pkgs.sops
          runtimeContract
          sopsCredential
        ];
        text = builtins.readFile ../../ops/activation/enroll-service-host-secrets.sh;
      };
    in
    {
      apps.enroll-services-credential = {
        program = "${enrollServicesCredential}/bin/enroll-services-credential";
        meta.description = "Enroll a credential in its configured SOPS file";
      };

      apps.enroll-service-host-secrets = {
        program = "${enrollServiceHostSecrets}/bin/enroll-service-host-secrets";
        meta.description = "Install a credential profile on a service host";
      };

      apps.generate-services-credential = {
        program = "${generateServicesCredential}/bin/generate-services-credential";
        meta.description = "Generate and store a credential in SOPS";
      };

      packages = {
        enroll-service-host-secrets = enrollServiceHostSecrets;
        enroll-services-credential = enrollServicesCredential;
        generate-services-credential = generateServicesCredential;
      };

      checks.services-activation-contract =
        pkgs.runCommandLocal "services-activation-contract-check"
          {
            nativeBuildInputs = [
              python
              pkgs.age
              pkgs.sops
              pkgs.shellcheck
              runtimeContract
            ];
          }
          ''
            export PYTHONPATH=${../../ops/activation}
            export PYTHONPYCACHEPREFIX="$TMPDIR/pycache"
            python -m unittest discover \
              -s ${../../ops/activation/tests} -p 'test_*.py'
            python -m compileall -q ${../../ops/activation}
            shellcheck \
              ${../../ops/activation/enroll-service-host-secrets.sh} \
              ${../../ops/activation/enroll-services-credential.sh} \
              ${../../ops/activation/generate-services-credential.sh}
            runtime-contract --repository-root ${inputs.self} schema >/dev/null
            touch "$out"
          '';
    };
}
