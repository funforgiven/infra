# Sroster

Review [public and private routes](routes.yaml) together. Issue each phBot
installation a separate revocable credential from the production owner's
Installations page. Keep credentials and configuration on the Windows host.
Use [separate Pocket ID clients](../../../tofu/pocket-id/main.tf) for development
and production. Grant players only `sroster-players` access. Check external
sign-in, callbacks, shared-link scope and revocation, publisher authorization
and telemetry after [releases](https://github.com/funforgiven/sroster/blob/main/docs/deployment.md).

- The API uses a single replica and a Ceph RWO claim for its SQLite database and WAL. The claim opts into the existing Velero volume snapshots. Take an application-consistent snapshot with `/opt/sroster/tools/snapshot.py backup` inside the API container before a schema upgrade. Use a compatible pre-upgrade copy for rollback and verify the restored state on an isolated volume before reconnecting publishers. See the [backup runbook](../../infrastructure/velero/schedules/README.md).
- The API mounts a separate read-only Ceph claim for the Legion item icons and 2D terrain. Prepare the two `manifest.json` directories and their PNG files using the [Sroster importers](https://github.com/funforgiven/sroster#configure-private-2d-terrain) and the matching locally installed client and phBot catalog. Stage a complete versioned directory on the claim with a temporary non-root pod, validate it with the API image and remove the pod before changing the deployment paths. The upload derives from local game files and contains only prepared PNGs and manifests. Keep the catalog private and omit the item importer's `--public` option. The API authorizes asset reads against the character and grant.
- The API keeps its on-demand PNG cache on the separate writable `sroster-discovered-assets` Ceph claim. This cache can be rebuilt from eligible publishers and stays outside the application database backup. The phBot `SrosterAssets` worker sends renders only when an authorized view requests a cache miss. Packaged art serves immediately and both paths use current character access. Stage worker and publisher updates on a test client before the rest of the fleet. [Publisher worker setup](https://github.com/funforgiven/sroster#discover-missing-2d-assets-from-phbot)
- The private 3D viewer uses `world3d.sqlite3` on the same discovery claim for its on-demand cache. Use the current `SrosterAssets` worker and decoder on the Windows host. The viewer asks for per-region consent before requesting a native cache miss. [3D asset configuration](https://github.com/funforgiven/sroster#configure-private-3d-world-assets)

## Telegram alerts

Create a dedicated production bot with BotFather (`@<sroster-telegram-bot>`), which issues its API token. Store the token, username and independently generated webhook secret as `SROSTER_TELEGRAM_BOT_TOKEN`, `SROSTER_TELEGRAM_BOT_USERNAME` and `SROSTER_TELEGRAM_WEBHOOK_SECRET` under `stringData` in `telegram.sops.yaml`. Edit that file with SOPS so only ciphertext enters Git. The API also uses the existing `SROSTER_ALERT_KEY` from `sroster-runtime`. Keep this key stable so existing links remain readable. [BotFather setup](https://core.telegram.org/bots/features#botfather) · [Sroster Telegram configuration](https://github.com/funforgiven/sroster#configure-telegram-alerts)

After Flux has reconciled a new bot configuration, run the image's registration helper from the private deployment root. It uses the pod's secret environment and confirms Telegram registered the expected public HTTPS URL. The existing `/api` route already serves the webhook.

```sh
nix run .#cluster-access --accept-flake-config -- cluster -- kubectl -n sroster exec deployment/sroster-api -- \
  python3 /opt/sroster/tools/configure_telegram.py
```

When rotating the token or webhook secret, update the SOPS file and increment the `sroster.homelab.internal/telegram-config` pod annotation in the same commit. Reconcile the release before running the helper again. Confirm the private deep link from **Alerts**, the Telegram confirmation, a test receipt, a selected alert and disconnect. [Telegram webhooks](https://core.telegram.org/bots/api#setwebhook)
