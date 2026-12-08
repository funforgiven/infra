# Credential enrollment and recovery

The single homelab cluster consumes concrete SOPS Secrets beside each workload.
Non-secret credential and backup contracts live here; encrypted homelab
enrollment inputs live under `secrets/homelab/` (`service-runtime.sops.yaml`,
`host-runtime/`, `mail-gcp/`, `netbird-policy/`).
`runtime-contract.yaml` declares each input's destination, generation or external
provisioner. Host-only inputs are in `secrets/homelab/host-runtime/`; they are not a Flux bundle.
Host and Flux age identities are backed up in `../../secrets/escrow/age-bootstrap.yaml`.
Each host has its own SSH keys in `../../nix/hosts/cluster/<host>.sops.yaml`.

On restore, reuse the enrolled values; do not generate replacement secrets or
initialize backup repositories. Restore runtime, signing, database, backup,
OIDC, radio and device identities before starting writers.

## Local encrypted updates

Run from the repository root with the operator age identity available. Inspect
the contract or a command's help before an enrollment:

```sh
nix run .#runtime-contract -- --help
nix run .#enroll-services-credential -- --help
nix run .#generate-services-credential -- --help
nix run .#render-cluster-credentials
```

Enrollment reads secret values through the supported private input mechanism;
do not put values in arguments, tracing or terminal output. The renderer updates
encrypted concrete B2 (Velero and NetBird Barman), monitoring, game and media
inputs from local enrollment.
It keeps unrelated app keys and does not contact Kubernetes or a provider.
Review the resulting ciphertext/file changes before publishing a deployment.

For changed OIDC clients, feed the complete identity OpenTofu outputs through
stdin:

```sh
tofu -chdir=tofu/identity output -json | \
  nix run .#render-cluster-credentials -- --identity-outputs-stdin
```

Set up the provider backend as described in the
[providers README](../../tofu/README.md). That
pipeline does not apply provider changes.
The renderer requires all six client ID/secret pairs and updates Grafana, media, MAS's matching ZITADEL upstream and NetBird's policy
inputs. App signing/session material and other MAS upstreams are left
unchanged. Incomplete outputs fail before decryption or writes.

## External provisioners and host delivery

Backblaze, Telegram and Resend credential helpers call external APIs;
they create or rotate external credentials. Keep resource IDs, scoped
credentials, bucket prefixes and Restic/Kopia passwords stable. Never run
`initialize-services-restic` over an existing repository as recovery.

`enroll-service-host-secrets` transfers a selected profile over verified SSH
using private stdin and changes the destination host. UniFi's guest identity
and backup inputs are documented in its [runbook](../../cluster/apps/unifi/README.md).
Home automation's credentials
are mounted through its Kubernetes deployment.

cert-manager owns gateway TLS renewal.

## Rotate the GCP mail backup writer

GCP mail uses the historical `services/hosts/mail-aws/` B2 prefix. Its Restic
repository is in `v2/` underneath that prefix. Use the dedicated command from
an approved repository checkout and keep the same stage directory across retries.
The two private issuer files live in `~/.local/state/infra-rotation-intake/backblaze/`.
Their names are `B2_MASTER_APPLICATION_KEY_ID.key` and `B2_MASTER_APPLICATION_KEY.key`.
The command uses the personal hybrid age identity to verify the recovery copy.

1. Run `nix run .#rotate-mail-backup-writer -- stage`. It checks the existing
   mail writer ID against the issuer inventory and authorizes the existing key
   against the exact account, single bucket, prefix, and capability set. A
   second writer with the same canonical name can coexist with the first.
   Both pairs are saved in `mail-gcp/mail-writer.json.age` under the intake
   directory. A second `stage` verifies the existing replacement. If creation
   was interrupted before B2's one-time key was saved, the encrypted intent
   prevents another create. Check both IDs in B2 before archiving that intent.
2. Using the candidate, upload a small randomly named canary under the mail
   prefix, download and compare it, and delete its exact new file version.
   Verify `restic cat config` against the existing `v2` repository using the
   current repository password. Coordinate with other editors of the shared
   host-runtime SOPS document, then run `nix run .#rotate-mail-backup-writer -- select`.
   This publishes the two fields together in the local encrypted document.
3. Verify the currently enabled `homelab-mail` Secret Manager `mail-backup`
   version matches the previous pair. Preserve its version number for rollback.
   Construct the next version from that payload, replacing only the two
   `MAIL_AWS_BACKUP_B2_APPLICATION_KEY*` fields. Stream the complete JSON
   through stdin to `gcloud secrets versions add mail-backup --project=homelab-mail --data-file=-`.
   Confirm the new version decrypts to the expected payload. Refresh only
   `/run/stalwart-secrets/backup` by an atomic root-only file replacement over
   IAP. The mail service continues running on its existing credentials.
4. Run `mail-operations@backup.service` and then
   `mail-operations@restore-check.service`. Verify a
   fresh `mail-gcp` snapshot, archive checksums, SQLite integrity, and PostgreSQL
   archive validation. Publish the tested ciphertext. Only after those checks,
   retire the *previous ID* from the checkpoint after matching its account and
   scope again. Both writers share a name. Keep the issuer only until all
   requested rotations finish, then clear its local intake files.

Before retirement, `nix run .#rotate-mail-backup-writer -- rollback` restores
only the two previous SOPS fields. If the Google or VM copy has changed,
republish the saved previous Google payload as a new version, restore the VM
backup file atomically, and rerun the same backup and restore checks. Leave
both B2 keys active while diagnosing any failure. During the overlap, avoid
`reconcile-services-backblaze apply --rotate`, which can revoke keys with
the same name before dependent services have adopted the replacement.
