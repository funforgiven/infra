# Stalwart on Google Cloud

The Mail project (`<gcp-mail-project>`) serves `example.invalid` from Belgium. An immutable NixOS `e2-micro` VM built from [`nix/hosts/mail-gcp`](../../nix/hosts/mail-gcp/) accepts SMTP on port 25 and JMAP over HTTPS on port 443. The restored Stalwart registry routes outbound mail through Resend on TLS port 465. Keep the pinned Stalwart version in [`_packages.nix`](../../nix/hosts/mail-gcp/_packages.nix) compatible with the registry when replacing a host.

PostgreSQL 17 runs on a zonal Cloud SQL Enterprise `db-f1-micro` with private IP. The host connects through the loopback Cloud SQL Auth Proxy (`mail-sql.service`) with automatic IAM authentication. The VM identity owns the mail tables. Message bodies use the GCS XML endpoint and the existing `blobs/` key prefix. A separate service account has object access only on the mail bucket. The VM reads its HMAC key and mail credentials from Secret Manager on boot (`mail-secrets.service`). Restart `mail-secrets.service` and `stalwart.service` after credential rotation.

## Infrastructure, image build, and budget

The [OpenTofu root](../../tofu/mail-gcp/) uses the private, versioned `gs://<gcp-mail-project>-infra-state` backend and deploys `stalwart` from an immutable UEFI NixOS GCE image (Shielded VM with vTPM and integrity monitoring enabled; Secure Boot disabled for custom NixOS images).

In `infra-private`, `.github/workflows/tofu-mail-gcp.yml` builds `.#packages.x86_64-linux.mail-gcp-image` deterministically whenever `nix/hosts/mail-gcp` or `nixpkgs` changes, uploads the `.raw.tar.gz` tarball to `gs://<gcp-mail-project>-images` (14-day lifecycle), registers a Compute Engine image in family `nixos-mail-gcp` (`UEFI_COMPATIBLE,VIRTIO_SCSI_MULTIQUEUE`), and applies `tofu/mail-gcp` via keyless GCP Workload Identity Federation. Local validation runs `nix build .#checks.x86_64-linux.mail-gcp-vm-test --no-link --accept-flake-config` and `tofu -chdir=tofu/mail-gcp test`.

At 730 hours/month, the Belgium E2 micro is about $6.73, Cloud SQL micro $7.67, and the in-use IPv4 address $3.65. Allow roughly $20–25/month in total for light use, including 20 GiB standard VM disk, 10 GiB SQL HDD, backups, object storage and operations. Traffic, data growth, taxes, and off-provider services affect actual charges. The shared-core database has no Cloud SQL SLA. Automatic SQL disk growth stops at 30 GiB. [VM pricing](https://cloud.google.com/compute/vm-instance-pricing), [Cloud SQL pricing](https://cloud.google.com/sql/pricing), [network pricing](https://cloud.google.com/vpc/network-pricing).

Cloud Billing alerts at 50%, 80% and 100% of a project-specific monthly budget before credits (configured in `infra-private`). Thresholds send notifications and allow service to continue running.

## Access and monitoring

Use the repository's OS Login helper ([`admin-ssh.sh`](./admin-ssh.sh)) for shell or CLI administration. It calls stock `gcloud` over IAP, pins the instance-specific composite host key (`MAIL_SSH_KNOWN_HOSTS`), and registers a ten-minute ML-DSA-44/Ed25519 operator key. The helper revokes the grant at exit. NixOS OpenSSH requires `ssh-mldsa44-ed25519` host and user signatures, `mlkem768x25519-sha256` key exchange, and a 256-bit AEAD cipher, backed by Google OS Login. The browser SSH button and clients without composite signatures cannot connect.

```sh
GCP_MAIL_PROJECT=<gcp-mail-project> \
  MAIL_SSH_KNOWN_HOSTS=/path/to/infra-private/machines/mail-gcp/ssh-known-hosts \
  machines/mail-gcp/admin-ssh.sh
GCP_MAIL_PROJECT=<gcp-mail-project> \
  MAIL_SSH_KNOWN_HOSTS=/path/to/infra-private/machines/mail-gcp/ssh-known-hosts \
  machines/mail-gcp/admin-ssh.sh 'sudo -n systemctl is-active stalwart'
```

The management listener binds to `127.0.0.1:8081`. Administrative credentials are restricted to loopback. The public management and account panels are disabled. IAP replaces the retired AWS WireGuard administration path.

Once `monitor_delivery` is enabled, Google Monitoring checks the public HTTPS endpoint (`/jmap/session`) independently and alerts the external operator mailbox when health telemetry stops. The host checks authenticated JMAP, SMTP STARTTLS, TLS expiry, queue age and recovery freshness (`mail-health.timer`). The half-hourly canary (`mail-canary.timer`) sends via Resend to the public MX, downloads the attachment through JMAP, verifies it, then deletes the probe message.

## SSH recovery and immutable updates

All binaries, units, and OpenSSH configuration are baked into the NixOS image (no guest apt/package drift or `metadata_startup_script`). On boot, `mail-ssh-announce.service` writes `MAIL_SSH_PUBLIC boot ssh-mldsa44-ed25519 <key> <boot-id>` to serial port 1 so operators can pin the new instance ID and host key after a VM replacement.

An operator with instance metadata write access and serial-output read access can recover SSH without a guest login. Set the `mail-ssh-recovery-request` instance attribute to `verify-<nonce>` or `restore-<nonce>`, using a fresh random 32-character lowercase hexadecimal nonce. `mail-ssh-recovery.timer` checks every 30 seconds:

- `verify` validates both the PQ `sshd` configuration and the emergency stock OS Login fallback (`mail-stock-sshd.service`) and writes `MAIL_SSH_RECOVERY <nonce> verify OK <boot-id>` plus `MAIL_SSH_PUBLIC <nonce> ...` to serial port 1.
- `restore` additionally persists `/var/lib/mail-ssh-recovery/stock-requested`, stops the PQ `sshd.service`, and starts `mail-stock-sshd.service` (retaining OS Login over IAP across reboots until an operator clears the marker or replaces the VM).

Read only the record matching your request and remove the metadata attribute afterward. The interactive serial console can remain disabled.

```bash
scope=(--project=<gcp-mail-project> --zone=europe-west1-b)
nonce=$(openssl rand -hex 16)
gcloud compute instances add-metadata stalwart "${scope[@]}" \
  --metadata="mail-ssh-recovery-request=verify-$nonce"
# Allow up to a minute for the timer, then read the matching status and key.
gcloud compute instances get-serial-port-output stalwart "${scope[@]}" \
  --port=1 --start=-64000 | grep -F " $nonce "
gcloud compute instances remove-metadata stalwart "${scope[@]}" \
  --keys=mail-ssh-recovery-request
```

## Recovery

Cloud SQL retains 14 daily backups and seven days of transaction logs. The regional blob bucket keeps noncurrent object generations for 90 days. Pair a restored database with the blob generations visible at its restore timestamp, including objects that were subsequently deleted. Rehearse in a separate bucket and database before changing production. Preserve the IAM user's database grants when restoring to a different instance.

The nightly offsite Restic backup (`mail-backup.timer`) contains a Vandelay archive of the primary mailbox and a full PostgreSQL dump. It writes to Cloudflare R2 (`mail-gcp-v1` prefix, provisioned by `tofu/r2`) using credentials synced to Google Secret Manager (`mail-backup`) with the host and tag `mail-gcp`. The weekly restore check (`mail-restore-check.timer`) downloads the latest snapshot, verifies file hashes and SQLite integrity, checks the PostgreSQL archive with `pg_restore --list`, and prunes unused pack data. Backups retain 14 daily, eight weekly, and 12 monthly snapshots. Live migration receipts and host-specific notes live in `infra-private/machines/mail-gcp/README.md`.

```sh
sudo systemctl start mail-operations@backup.service
sudo systemctl start mail-operations@restore-check.service
sudo systemctl list-timers 'mail-*'
```
