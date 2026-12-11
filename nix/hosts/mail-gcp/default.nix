{
  inputs,
  lib,
  ...
}:
{
  perSystem =
    {
      pkgs,
      system,
      ...
    }:
    lib.optionalAttrs (system == "x86_64-linux") {
      packages.mail-gcp-image =
        (inputs.nixpkgs.lib.nixosSystem {
          inherit system;
          modules = [ ./_gce-image.nix ];
        }).config.system.build.googleComputeImage;

      checks.mail-gcp-vm-test = pkgs.testers.runNixOSTest {
        name = "mail-gcp-vm-test";
        nodes.mail =
          { pkgs, ... }:
          {
            imports = [ ./_runtime.nix ];

            services.mailGcp = {
              enable = true;
              enableSwap = false;
              metadataBaseUrl = "http://127.0.0.1:18088";
              serialConsole = "/run/mail-serial-test.log";
            };

            systemd.services.mock-gce-metadata = {
              description = "Mock GCE metadata server for mail-gcp VM test";
              wantedBy = [ "multi-user.target" ];
              before = [
                "mail-metadata.service"
                "mail-ssh-recovery.service"
              ];
              serviceConfig = {
                Type = "simple";
                ExecStart = pkgs.writeShellScript "mock-gce-metadata" ''
                  mkdir -p /run/mock-metadata
                  printf '%s' "test-mail-project" > /run/mock-metadata/mail-project
                  printf '%s' "example.invalid" > /run/mock-metadata/mail-domain
                  printf '%s' "owner" > /run/mock-metadata/mail-owner
                  printf '%s' "test-mail-project:europe-west1:stalwart" > /run/mock-metadata/mail-sql
                  printf '%s' "mail-runtime@test-mail-project.iam" > /run/mock-metadata/mail-db-user
                  printf '%s' "test-mail-project-blobs" > /run/mock-metadata/mail-bucket
                  printf '%s' "false" > /run/mock-metadata/mail-runtime
                  printf '%s' "false" > /run/mock-metadata/mail-monitor
                  exec ${pkgs.python3}/bin/python3 - <<'PY'
                  from http.server import BaseHTTPRequestHandler, HTTPServer
                  from pathlib import Path

                  ROOT = Path("/run/mock-metadata")

                  class Handler(BaseHTTPRequestHandler):
                      def do_GET(self):
                          if self.headers.get("Metadata-Flavor") != "Google":
                              self.send_response(403)
                              self.end_headers()
                              return
                          prefix = "/computeMetadata/v1/instance/attributes/"
                          if not self.path.startswith(prefix):
                              self.send_response(404)
                              self.end_headers()
                              return
                          name = self.path[len(prefix):]
                          target = ROOT / name
                          if not target.is_file():
                              self.send_response(404)
                              self.end_headers()
                              return
                          data = target.read_bytes()
                          self.send_response(200)
                          self.send_header("Content-Length", str(len(data)))
                          self.end_headers()
                          self.wfile.write(data)
                      def log_message(self, *args):
                          pass

                  HTTPServer(("127.0.0.1", 18088), Handler).serve_forever()
                  PY
                '';
              };
            };

            systemd.services.mail-metadata = {
              after = [ "mock-gce-metadata.service" ];
              requires = [ "mock-gce-metadata.service" ];
            };
          };

        testScript = ''
          mail.wait_for_unit("multi-user.target")
          mail.wait_for_unit("sshd.service")
          mail.wait_for_unit("mail-metadata.service")
          mail.wait_for_unit("mail-ssh-announce.service")

          # 1. Verify runtime metadata env file
          env_txt = mail.succeed("cat /run/mail-runtime.env")
          assert "MAIL_GCP_PROJECT=test-mail-project" in env_txt, env_txt
          assert "MAIL_DOMAIN=example.invalid" in env_txt, env_txt
          assert "MAIL_SQL_INSTANCE=test-mail-project:europe-west1:stalwart" in env_txt, env_txt
          assert "MAIL_RUNTIME=false" in env_txt, env_txt

          # 2. Verify PQ OpenSSH + OS Login effective config and serial host-key announcement
          eff = mail.succeed("sshd -T").lower()
          assert "kexalgorithms mlkem768x25519-sha256" in eff, eff
          assert "hostkeyalgorithms ssh-mldsa44-ed25519" in eff, eff
          assert "pubkeyacceptedalgorithms ssh-mldsa44-ed25519" in eff, eff
          assert "authorizedkeyscommand /etc/ssh/authorized_keys_command_google_oslogin %u" in eff, eff
          assert "authorizedkeysfile /dev/null" in eff, eff
          assert "permitrootlogin no" in eff, eff

          serial = mail.succeed("cat /run/mail-serial-test.log")
          assert "MAIL_SSH_PUBLIC boot ssh-mldsa44-ed25519 " in serial, serial

          # 3. Verify CA bundle and all pinned binaries are installed and executable
          mail.succeed("test -s /etc/ssl/certs/ca-certificates.crt")
          mail.succeed("stalwart --version")
          mail.succeed("stalwart-cli --version")
          mail.succeed("vandelay --version")
          mail.succeed("cloud-sql-proxy --version")
          mail.succeed("restic version")
          mail.succeed("psql --version")
          mail.succeed("mail-operations --help")

          # 4. Verify all 5 timers are active and runtime units cleanly skipped when MAIL_RUNTIME=false
          for timer in (
              "mail-backup.timer",
              "mail-restore-check.timer",
              "mail-canary.timer",
              "mail-health.timer",
              "mail-ssh-recovery.timer",
          ):
              mail.wait_for_unit(timer)

          for unit in ("mail-secrets.service", "stalwart.service", "mail-stock-sshd.service"):
              assert mail.succeed(f"systemctl show -p ActiveState --value {unit}").strip() == "inactive"
          assert mail.succeed("systemctl show -p Result --value mail-secrets.service").strip() == "exec-condition"
          assert mail.succeed("systemctl show -p Result --value stalwart.service").strip() == "exec-condition"

          # 5. Verify metadata-triggered SSH recovery: verify-<nonce>
          verify_nonce = "0123456789abcdef0123456789abcdef"
          mail.succeed(f"printf 'verify-{verify_nonce}' > /run/mock-metadata/mail-ssh-recovery-request")
          mail.succeed("systemctl start mail-ssh-recovery.service")
          serial = mail.succeed("cat /run/mail-serial-test.log")
          assert f"MAIL_SSH_RECOVERY {verify_nonce} verify OK " in serial, serial
          assert f"MAIL_SSH_PUBLIC {verify_nonce} ssh-mldsa44-ed25519 " in serial, serial

          # 6. Verify metadata-triggered SSH recovery: restore-<nonce> switches to stock OS Login sshd
          restore_nonce = "fedcba9876543210fedcba9876543210"
          mail.succeed(f"printf 'restore-{restore_nonce}' > /run/mock-metadata/mail-ssh-recovery-request")
          mail.succeed("systemctl start mail-ssh-recovery.service")
          mail.wait_for_unit("mail-stock-sshd.service")
          mail.succeed("test -f /var/lib/mail-ssh-recovery/stock-requested")
          assert mail.succeed("systemctl is-active sshd.service || true").strip() != "active"
          serial = mail.succeed("cat /run/mail-serial-test.log")
          assert f"MAIL_SSH_RECOVERY {restore_nonce} restore OK " in serial, serial
        '';
      };
    };
}
