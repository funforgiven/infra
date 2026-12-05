# Secrets

Commit secret values only as SOPS ciphertext. Recipient rules live in
[`../.sops.yaml`](../.sops.yaml). Never decrypt a secret into a tracked path,
pass it as a command argument, or print it during validation.

This directory holds workstation, host, network, and offline recovery material.
Kubernetes workload secrets are generally stored beside the deployment that
consumes them. The Nix modules, runtime credential schemas, and SOPS documents
are the inventory; this README does not duplicate every key.

Windows and WSL local accounts are kept in [`windows-gorgonzola.yaml`](windows-gorgonzola.yaml).
[`local-recovery.yaml`](local-recovery.yaml) holds old intake credentials and
Ricotta/media-account passwords.
Both documents use the personal recovery recipient and are not deployed to hosts.

## Recovery keys

The personal hybrid recovery identity is in
`~/.config/sops/age/recovery-pq.txt`. Its public recipient is in
[`recovery-age.pub`](recovery-age.pub). Keep the private file in an independent
vault. The workstation's default `~/.config/sops/age/keys.txt` contains the
current and historical identities so ordinary SOPS commands work for both.
On a recovered workstation, restore the hybrid file first and use
`export SOPS_AGE_KEY_FILE="$HOME/.config/sops/age/recovery-pq.txt"`.
Test a restored copy with the command below. Run it from the repository root
in a shell with the pinned SOPS CLI. The empty home prevents another identity
from satisfying the test.

```sh
probe_home=$(mktemp -d)
env -i PATH="$PATH" HOME="$probe_home" XDG_CONFIG_HOME="$probe_home" \
  SOPS_AGE_KEY_FILE=/private/path/to/restored-recovery-pq.txt \
  sops decrypt secrets/age-bootstrap.yaml >/dev/null
rmdir "$probe_home"
```

[`age-bootstrap.yaml`](age-bootstrap.yaml) is encrypted only to personal recovery.
It contains separate `workstation`, `pecorino`, `taleggio`, `asiago` and `flux`
identities. Provision only the named identity to each destination. NixOS reads
`/var/lib/sops-nix/age-pq.txt`, owned by root with mode `0600`, including during
early user activation. Standalone Home Manager reads the personal hybrid file.
Flux reads the `pq.agekey` field in `flux-system/sops-age`. Each cluster node
can read its own SSH keys and password hash, plus the shared K3s and backup
inputs. The workstation's machine identity cannot decrypt individual node files. Historical
cluster identities are retained under personal recovery in `kubernetes.yaml`.
See the [host enrollment and reinstall procedure](../components/nix/servers/README.md#reinstall-a-host--rebuild-the-cluster).

Backblaze restore readers, backup decryption identities, and the ZITADEL
break-glass credential are administrator recovery material. They are not
deployed by sops-nix or injected into the cluster.

The `zitadel_client_encrypted_restore` entry in `backblaze.yaml` holds the
separate Backblaze reader for `undercloud/zitadel/client-encrypted-v2/`.
The provider's read-only preset includes scoped download sharing. The reader
recovered a matching encrypted object and was denied both a write and a list
of the older sibling archive. Restoring database contents also requires the
matching client-side encryption credentials.

The archived Hermes and Home Assistant Restic repositories have a separate
read-only B2 credential per host. The `archived_hosts.hermes` and
`archived_hosts.home_assistant` entries in `backblaze.yaml` contain the
bucket prefix, application key pair and original Restic password. Use the
documented S3 endpoint and add `--no-lock` to Restic list and restore commands
because these credentials cannot create lock objects. [Backup destination](../deployments/homelab/credentials/backup-destination.yaml)

Recovery checkpoints in Backblaze decrypt with the age identity at
`undercloud.etcd_recovery.age_identity` in [`backblaze.yaml`](backblaze.yaml);
the scoped download credential is in
`deployments/homelab/cluster/infrastructure/velero/credentials.sops.yaml`. Both
decrypt with the personal age key, so they work without the cluster.

Encrypted archives from the old deployment, kept for reference: `cloud-hosts.yaml`,
`capi-management-kubeconfig.sops`, `migration-state.sops.yaml` and
`source-certificates-and-state.sops.yaml`.

## Edit a secret

Use the repository-pinned SOPS CLI:

```sh
nix run .#sops --accept-flake-config -- secrets/routeros.yaml
nix run .#sops --accept-flake-config -- path/to/workload-secrets.sops.yaml
```

Generate a replacement account password hash with `mkpasswd -m yescrypt`, then
update `users/funforgiven/password_hash` in `password-hashes.yaml`.

Server installation uses the corresponding `deployments/homelab/hosts/<host>.sops.yaml`
for SSH identities and account password hashes. Password SSH login stays disabled. Host
key and age bootstrap are described in the
[server README](../components/nix/servers/README.md).

GitHub account authentication and Git signing use separate entries in
[`operator-ssh.yaml`](operator-ssh.yaml). Register [`github-login.pub`](github-login.pub)
as an authentication key and [`git-signing.pub`](git-signing.pub) as a signing
key. After enrollment, check the account with `ssh -T git@github.com`, fetch
with the normal repository remote, and verify a disposable signed commit with
`git verify-commit`. The workstation pins GitHub's Ed25519 host key and
requires `mlkem768x25519-sha256` for key exchange. Account and commit
signatures currently use Ed25519. Keep the historical verification keys for
old commits. [`github-ssh-key.sops`](github-ssh-key.sops) retains the former
shared private key for legacy hosts pending enrollment.

Flux verifies the head of `main` with the current deployment signer. For a
rollback, verify the historical commit with `git verify-commit`, then publish
the required revert as a new commit signed by the current key. The workstation
keeps the July public key in its historical allowed signers. Before changing
the Flux trust Secret, verify a disposable signed revision with the proposed
public key in a separate Flux GitRepository and keep the running source healthy.

After changing a secret consumed by the NixOS controller, apply the host
configuration so sops-nix refreshes its runtime file:

```sh
sudo nixos-rebuild switch --flake .#parmigiano --accept-flake-config
```

Restart or reconcile the affected consumer after the new value is present.

## AirVPN workstation cutover

On 5 December 2026, Parmigiano switched its qBittorrent namespace to the
replacement AirVPN device using two persistent systemd overrides. These take
precedence over the native WireGuard units, including after a rebuild. The
provider forwards TCP and UDP port `34593` to this device. The desired peer and
runtime secret names are in the [qBittorrent module](../components/nix/qbittorrent-airvpn.nix).

During the next deployment of that module and [its ciphertext](airvpn.yaml),
confirm that the native units use the new tunnel addresses and that both
`/run/secrets/airvpn-*` credentials match the deployed device. For the private
key, compare the output of `wg pubkey` with the namespace interface's public
key. Compare the PSK privately with the host-encrypted `preshared-key.cred`
using `cmp -s`. Keep secret values out of the terminal and journal.

In a maintenance window, move `95-infra-airvpn-rotation.conf` out of the
`wireguard-airvpn.service.d` and `wireguard-airvpn-peer-toliman.service.d`
directories under `/etc/systemd/system.control/`. Run `systemctl daemon-reload`,
stop the peer and interface, then start the interface followed by the peer.
Check the public key and fresh handshake inside `qbittorrent`, HTTPS over IPv4
and IPv6, and the provider's port test with qBittorrent listening. If a check
fails, restore both overrides, reload systemd and repeat the unit restart.
After the native configuration passes, remove the two saved overrides, the
`/nix/var/nix/gcroots/infra-airvpn-rotation` link and the two encrypted
credentials in `/var/lib/infra-airvpn-rotation/`.

## Atollion GitHub CLI token

Create a fine-grained personal access token at
<https://github.com/settings/personal-access-tokens/new> with these limits:

- Resource owner: `funforgiven`
- Repository access: only `atollion`
- Repository permissions: Contents read-only, Issues read/write, and Pull
  requests read/write
- A short expiration appropriate for the current work period

Do not use a classic personal access token. Open the SOPS document with the
repository-pinned CLI and replace `codex/atollion_github_cli_token` with the
new `github_pat_...` value:

```sh
nix run .#sops --accept-flake-config -- secrets/api-tokens.yaml
```

The Home Manager `gh` wrapper reads the deployed secret only when its current
Git root is `~/dev/atollion`, sets `GH_REPO=funforgiven/atollion`, and rejects
`gh auth` commands. The repository's Codex config limits sandbox networking to
GitHub domains. Apply the host configuration after enrolling or rotating the
token, then verify from inside Atollion with `gh repo view`.

## External credential intake

Ignored `*.key` files are one-way intake files, not a secret store. Each file
must be a non-symlink with mode `0600` and contain exactly one value. The current
external intake names are:

| File | Issuer and use |
| --- | --- |
| `B2_MASTER_APPLICATION_KEY_ID.key` | Temporary Backblaze key ID used to create scoped writers |
| `B2_MASTER_APPLICATION_KEY.key` | Temporary Backblaze key used to create scoped writers |
| `INFRA_TELEGRAM_BOT_TOKEN.key` | Infrastructure alert bot token |
| `ND_LASTFM_APIKEY.key` | Navidrome Last.fm application key |
| `ND_LASTFM_SECRET.key` | Navidrome Last.fm application secret |
| `DISCORD_MUSIC_BOT_TOKEN.key` | Private Muse Discord application bot token |
| `DISCORD_MUSIC_YOUTUBE_API_KEY.key` | Muse key restricted to YouTube Data API v3 |
| `RESEND_ADMIN_API_KEY.key` | Resend administration key used to create a scoped sending key |
| `FACTORIO_USERNAME.key` | Factorio account name used to publish the Space Age server |
| `FACTORIO_TOKEN.key` | Factorio service token used by the public matching server |
| `FACTORIO_GAME_PASSWORD.key` | Shared game password; generate and retain it in a password manager |
| `VALHEIM_GAME_PASSWORD.key` | Valheim shared game password; retain it in a password manager |
| `AWS_BOOTSTRAP_ACCESS_KEY_ID.key` | Temporary AWS identity used to create the mail provisioning identity |
| `AWS_BOOTSTRAP_SECRET_ACCESS_KEY.key` | Temporary AWS bootstrap secret |
| `INSTAWOW_CURSEFORGE_API_KEY.key` | CurseForge API key for instawow addon discovery |
| `INSTAWOW_GITHUB_TOKEN.key` | Optional separate GitHub token for instawow's API rate limit |

Enroll a declared value without echoing it:

```sh
nix run .#enroll-services-credential -- \
  --from-file --intake-directory /absolute/path/to/intake KEY
```

The enrollment tool truncates the intake file only after successful SOPS
encryption. Provider reconcilers may also consume a temporary bootstrap value to
create narrower credentials; they clear it only after the returned credentials
are encrypted and verified.

Generated passwords and provider-derived identifiers do not have intake files.
See the [service operations guide](../deployments/homelab/credentials/README.md)
for Backblaze, Telegram, Discord music, Resend, AWS mail, and host enrollment.
The Discord and YouTube issuance, least-privilege installation, rotation, and
playback checks are detailed in the
[Muse onboarding guide](../deployments/homelab/cluster/apps/media/MUSE.md).

WoW addon API credentials use a workstation-specific enrollment command:

```sh
nix run .#enroll-wow-addon-credentials --accept-flake-config -- --from-file
nix run .#enroll-wow-addon-credentials --accept-flake-config -- github --from-file
```

The first command consumes `secrets/INSTAWOW_CURSEFORGE_API_KEY.key`; the
optional second consumes `secrets/INSTAWOW_GITHUB_TOKEN.key`. Both use the same
mode-0600 intake convention, verify the encrypted result before clearing input,
and preserve other enrolled providers. Omitting `--from-file` prompts privately.
`secrets/instawow.json` is a SOPS binary document whose decrypted payload is
instawow's native access-token JSON. Its initial null providers are unenrolled.
Apply the workstation configuration after enrollment or rotation; sops-nix
deploys `/run/secrets/instawow-access-tokens` with mode `0400`, and Home Manager
links the instawow config to that file. Standalone Home Manager uses its own
sops-nix runtime path. Pinned addon archives use public URLs and do not require
the key to build. The addon lock and workflow are described in the root README.

## Runtime files

sops-nix decrypts only values declared by the active NixOS configuration. Files
are owned by their consumer account and use mode `0400` unless the service
requires a different mode.

RouterOS automation receives the following files.

| Runtime path | Use |
| --- | --- |
| `/run/secrets/homelab-routeros-ccr2004-login-password` | CCR2004 login |
| `/run/secrets/homelab-routeros-crs510-login-password` | CRS510 login |
| `/run/secrets/homelab-routeros-ccr2004-wireguard-private-key` | Administration WireGuard interface |
| `/run/secrets/homelab-routeros-ccr2004-wireguard-parmigiano-preshared-key` | Workstation WireGuard peer |

The workstation also installs its dedicated cluster administrator SSH key.
The runtime declarations live in
[`secrets.nix`](../components/nix/funforgiven/secrets.nix).

PPPoE credentials are encrypted recovery material because there is no
declarative runtime consumer. Omada credentials are decrypted only for a manual
reconciliation stream on standard input. Neither is exported to an environment
or written to a runtime file.

## Change recipients

Create a fresh native hybrid age identity in a new owner-only file outside Git:

```sh
nix shell .#age --command age-keygen -pq -o /private/path/new-identity.txt
```

For an additive enrollment, edit `.sops.yaml` and update each affected document:

```sh
nix run .#sops --accept-flake-config -- updatekeys PATH
```

Review the recipient diff and verify that both the personal recovery identity
and every required host or cluster identity can still decrypt their documents.

To retire a recipient, remove it from the rule and replace it while rotating the
SOPS data key. Supply public recipients as the arguments:

```sh
nix run .#sops --accept-flake-config -- rotate --rm-age "$OLD_RECIPIENT" --add-age "$NEW_RECIPIENT" --in-place PATH
```

Then rotate the underlying API token, SSH key, password, or provider credential.
Re-encryption cannot remove old ciphertext from Git history.

## Plaintext safety

- Do not use a root `.env` as secret storage.
- Do not redirect decrypted output into the repository or a predictable
  temporary file.
- Do not place credentials in command arguments, environment variables, plan
  files, screenshots, chat, or logs.
- Keep recovery readers and decryption identities separate from upload-only
  cluster credentials.
- Verify ciphertext and structure in reviews; do not reveal values to prove that
  an update succeeded.

## UniFi AP controller

`UNIFI_POLLER_USERNAME` and `UNIFI_POLLER_PASSWORD` are local read-only UniFi
credentials enrolled into `deployments/homelab/credentials/host-runtime/unifi.sops.yaml`.
Use a 24+ character random password accepted by the host enrollment profile.
`UNIFI_BACKUP_RESTIC_PASSWORD` is generated; the Backblaze reconciler owns
`UNIFI_BACKUP_B2_APPLICATION_KEY_ID` and `UNIFI_BACKUP_B2_APPLICATION_KEY`.
The writer is restricted to `services/hosts/unifi/`. Use the standard enrollment
commands and the [UniFi recovery runbook](../deployments/homelab/cluster/apps/unifi/README.md).
The origin CA private key stays on the VM and in its encrypted Restic backup;
only the verified public certificate is committed. WLAN PSKs are under
`wireless.psks` in `secrets/omada.yaml`.
