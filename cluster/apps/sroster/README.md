# Sroster

Sroster serves provisioned Silkroad players and anonymous viewers of owner-shared profiles at https://sroster.example.invalid. It runs alongside the PartyStats monitor during acceptance. The workloads and gateway routes are reconciled through the Sroster Flux stage.

- The public HTTPS route sends `/api` and `/auth` to the API and serves dashboard pages from the web app. `/api/live` uses the same origin and accepts a WebSocket upgrade. The web image returns 404 for reserved publisher paths.
- A provisioned player's remote phBot PC uses `https://sroster.homelab.internal/v1/report` and its own revocable installation credential. The public route forwards the publisher protocol and supports its long-lived telemetry socket. Every operation uses the installation bearer and the API checks the installation's scope. The existing 3D preview publisher remains on the LAN route during non-3D acceptance.
- The private HTTPS publisher route serves `/v1` on `sroster-publisher.example.invalid` through the LAN gateway. The live `/v1/telemetry/socket` path allows long-lived WSS connections under the same source-address authorization. Envoy admits the Windows host's network address and Axum requires a production installation credential. Issue that credential from the production owner's Installations page. Keep its file and phBot configuration on the Windows host.
- The API uses a single replica and a Ceph RWO claim for its SQLite database and WAL. The claim opts into the existing Velero volume snapshots. Take an application-consistent snapshot with `/opt/sroster/tools/snapshot.py backup` inside the API container before a schema upgrade. Use a compatible pre-upgrade copy for rollback and verify the restored state on an isolated volume before reconnecting publishers. See the [backup runbook](../../infrastructure/velero/schedules/README.md).
- The API mounts a separate read-only Ceph claim for the Legion item icons and 2D terrain. Prepare the two `manifest.json` directories and their PNG files using the [Sroster importers](https://github.com/funforgiven/sroster#configure-private-2d-terrain) and the matching locally installed client and phBot catalog. Stage a complete versioned directory on the claim with a temporary non-root pod, validate it with the API image and remove the pod before changing the deployment paths. The upload derives from local game files and contains only prepared PNGs and manifests. Keep the catalog private and omit the item importer's `--public` option. The API authorizes asset reads against the character and grant.
- The API keeps its on-demand PNG cache on the separate writable `sroster-discovered-assets` Ceph claim. This cache can be rebuilt from eligible publishers and stays outside the application database backup. The phBot `SrosterAssets` worker sends renders only when an authorized view requests a cache miss. Packaged art serves immediately and both paths use current character access. Stage worker and publisher updates on a test client before the rest of the fleet. [Publisher worker setup](https://github.com/funforgiven/sroster#discover-missing-2d-assets-from-phbot)
- The private 3D viewer uses `world3d.sqlite3` on the same discovery claim for its on-demand cache. Use the current `SrosterAssets` worker and decoder on the Windows host. The viewer asks for per-region consent before requesting a native cache miss. [3D asset configuration](https://github.com/funforgiven/sroster#configure-private-3d-world-assets)

The [Sroster release instructions](https://github.com/funforgiven/sroster/blob/main/docs/deployment.md) build the API and web images independently. Tag each build with its 12-character source Git revision. Export each local image to a Docker archive with `podman save --format docker-archive` or prepare an OCI image layout. From the infra checkout on the private network, use the Sroster Harbor publisher to upload each release candidate.

```sh
python3 ops/tools/publish_image.py sroster-api "$revision" "$api_archive"
python3 ops/tools/publish_image.py sroster-web "$revision" "$web_archive"
```

The destinations are `harbor.cloud.example.invalid/sroster/api` and `harbor.cloud.example.invalid/sroster/web`. Record the verified digest and corresponding source tag for each image in `workload.yaml`. The `sroster-registry` pull Secret uses the Sroster project’s pull-only Harbor robot for both repositories. The publisher credential stays with the operator. Runtime values and the pull credential are SOPS encrypted.

The [ZITADEL root](../../../tofu/identity/sroster.tf) puts development and production in separate projects. ZITADEL includes all client IDs in a project in the audience, and the API accepts the environment's client and project only. Update the `sroster.homelab.internal/oidc-config` pod annotation when rotating the injected client credentials. The public and LAN records are managed in the [DNS root](../../../tofu/dns/README.md).

For deployment acceptance, verify external HTTPS and provisioned sign-in, public link scope and revocation, and all six reporters. Keep the current PartyStats deployment serving until replacement checks pass.

## Telegram alerts

Create a dedicated production bot with BotFather (`@<sroster-telegram-bot>`), which issues its API token. Store the token, username and independently generated webhook secret as `SROSTER_TELEGRAM_BOT_TOKEN`, `SROSTER_TELEGRAM_BOT_USERNAME` and `SROSTER_TELEGRAM_WEBHOOK_SECRET` under `stringData` in `telegram.sops.yaml`. Edit that file with SOPS so only ciphertext enters Git. The API also uses the existing `SROSTER_ALERT_KEY` from `sroster-runtime`. Keep this key stable so existing links remain readable. [BotFather setup](https://core.telegram.org/bots/features#botfather) · [Sroster Telegram configuration](https://github.com/funforgiven/sroster#configure-telegram-alerts)

After Flux has reconciled a new bot configuration, run the image's registration helper from the infra root. It uses the pod's secret environment and confirms Telegram registered the expected public HTTPS URL. The existing `/api` route already serves the webhook.

```sh
nix run .#matrix-access -- cluster -- kubectl -n sroster exec deployment/sroster-api -- \
  python3 /opt/sroster/tools/configure_telegram.py
```

When rotating the token or webhook secret, update the SOPS file and increment the `sroster.homelab.internal/telegram-config` pod annotation in the same commit. Reconcile the release before running the helper again. Confirm the private deep link from **Alerts**, the Telegram confirmation, a test receipt, a selected alert and disconnect. [Telegram webhooks](https://core.telegram.org/bots/api#setwebhook)
