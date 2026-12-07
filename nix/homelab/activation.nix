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
      reconcilerApplication =
        name: script: extraInputs:
        pkgs.writeShellApplication {
          inherit name;
          runtimeInputs = [
            pkgs.gitMinimal
            pkgs.sops
          ]
          ++ extraInputs;
          text = ''
            export PYTHONPATH=${../../ops/activation}
            exec ${python}/bin/python ${script} "$@"
          '';
        };
      reconcileServicesBackblaze =
        reconcilerApplication "reconcile-services-backblaze"
          ../../ops/activation/reconcile_services_backblaze.py
          [ ];
      rotateMailBackupWriter =
        reconcilerApplication "rotate-mail-backup-writer" ../../ops/activation/rotate_mail_backup_writer.py
          [ pkgs.age ];
      initializeServicesRestic =
        reconcilerApplication "initialize-services-restic"
          ../../ops/activation/initialize_services_restic.py
          [ pkgs.restic ];
      reconcileServicesTelegram =
        reconcilerApplication "reconcile-services-telegram"
          ../../ops/activation/reconcile_services_telegram.py
          [ ];
      reconcileServicesResend =
        reconcilerApplication "reconcile-services-resend" ../../ops/activation/reconcile_services_resend.py
          [ ];
      awsMailCredentials =
        reconcilerApplication "aws-mail-credentials" ../../ops/activation/aws_mail_credentials.py
          [ pkgs.awscli2 ];
      enrollServiceHostSecrets = pkgs.writeShellApplication {
        name = "enroll-service-host-secrets";
        runtimeInputs = [
          pkgs.coreutils
          pkgs.gitMinimal
          pkgs.openssh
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

      apps.reconcile-services-backblaze = {
        program = "${reconcileServicesBackblaze}/bin/reconcile-services-backblaze";
        meta.description = "Update Backblaze backup settings and application keys";
      };

      apps.rotate-mail-backup-writer = {
        program = "${rotateMailBackupWriter}/bin/rotate-mail-backup-writer";
        meta.description = "Stage and select the Backblaze mail backup writer";
      };

      apps.initialize-services-restic = {
        program = "${initializeServicesRestic}/bin/initialize-services-restic";
        meta.description = "Initialize Restic repositories for service hosts";
      };

      apps.reconcile-services-telegram = {
        program = "${reconcileServicesTelegram}/bin/reconcile-services-telegram";
        meta.description = "Update Telegram bots and discover private chat IDs";
      };

      apps.reconcile-services-resend = {
        program = "${reconcileServicesResend}/bin/reconcile-services-resend";
        meta.description = "Create or rotate Stalwart's Resend API key";
      };

      apps.aws-mail-credentials = {
        program = "${awsMailCredentials}/bin/aws-mail-credentials";
        meta.description = "Enroll AWS mail credentials or copy the Resend key to AWS Secrets Manager";
      };

      packages = {
        enroll-service-host-secrets = enrollServiceHostSecrets;
        enroll-services-credential = enrollServicesCredential;
        generate-services-credential = generateServicesCredential;
        reconcile-services-backblaze = reconcileServicesBackblaze;
        initialize-services-restic = initializeServicesRestic;
        rotate-mail-backup-writer = rotateMailBackupWriter;
        reconcile-services-telegram = reconcileServicesTelegram;
        reconcile-services-resend = reconcileServicesResend;
        aws-mail-credentials = awsMailCredentials;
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
