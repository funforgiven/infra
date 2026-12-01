# Sroster

Sroster serves provisioned Silkroad players and anonymous viewers of owner-shared profiles at https://sroster.fahrican.com. It runs alongside the PartyStats monitor during acceptance. The workloads and gateway routes are reconciled through the Sroster Flux stage.

- The public HTTPS route sends `/api` and `/auth` to the API and serves the web app at all other paths. `/api/live` uses the same origin and accepts a WebSocket upgrade. The web image returns 404 for reserved publisher paths.
- The private HTTPS publisher route serves `/v1` on `sroster-publisher.fahrican.com` through the LAN gateway. Envoy admits Gorgonzola's network address and Axum requires a production installation credential. Issue that credential from the production owner's Installations page. Keep its file and phBot configuration on Gorgonzola.
- The API uses a single replica and a Ceph RWO claim for its SQLite database and WAL. The claim opts into the existing Velero volume snapshots. Take an application-consistent snapshot with `/opt/sroster/tools/snapshot.py backup` inside the API container before a schema upgrade. Use a compatible pre-upgrade copy for rollback and verify the restored state on an isolated volume before reconnecting publishers. See the [backup runbook](../../infrastructure/backups/README.md).

The web image and API image are built independently from [Sroster](https://github.com/funforgiven/sroster). Publish them to the homelab registry under the release revision and update the pinned digests in `workload.yaml`. Runtime values and the registry pull credential are SOPS encrypted. The production identity registration is managed in the [ZITADEL root](../../../../../components/homelab/providers/identity/sroster.tf). The public and LAN records are managed in the [DNS root](../../../../../components/homelab/providers/dns/README.md).

For deployment acceptance, verify external HTTPS and provisioned sign-in, public link scope and revocation, and all six reporters. Keep the current PartyStats deployment serving until replacement checks pass.
