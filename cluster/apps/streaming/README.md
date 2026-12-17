# Streaming stack (anime-only Usenet VFS)

Pure-ID, zero-permanent-media-disk personal anime streaming stack over LAN, WireGuard, and NetBird VPN (no public WAN routes).

## Architecture

- **[InfiniDysk](infinidysk.yaml)** (`infinidysk.ops.<domain>`): Usenet virtual filesystem over TorBox NNTP TLS (`nntp.torbox.app:563`, 10 connections), PostgreSQL-backed on [streaming-postgres](postgres.yaml), exposing WebDAV and Admin/SABnzbd APIs internally.
- **[anime-core](anime-core.yaml)**: Co-located pod running a read-only `rclone` FUSE sidecar (`16 GiB` RAM `emptyDir` VFS cache over InfiniDysk WebDAV), **Shoko Server v6** (`shoko.ops.<domain>`, `Drop Type: None`, AniDB ED2K hashing), and **Jellyfin 12** (`watch.<domain>`, native Pocket ID OIDC + baked Shokofin and SSO-OIDC plugins from [plugins/](plugins/)). Shoko's ED2K hash directly pre-warms Jellyfin's RAM cache without node pinning.
- **[anime-reconciler](reconciler/)**: Headless pure-ID reconciler (`reconciler.yaml`) syncing AniList (`CURRENT`, `REPEATING`, `PAUSED`, `PLANNING`) against TsukiHime REST, SeaDex, and optional ID-only AmeNZB, scoring releases with auto-synced upstream TRaSH Guides `[Anime] Remux-1080p` custom formats, performing make-before-break upgrades guarded by Shoko ED2K verification and Jellyfin active playback sessions.
- **[AniBridge](anibridge.yaml)**: Internal Jellyfin ↔ AniList watch-state sync (`disable_dropped_and_paused`, `prevent_regressions`).

## Access and backups

- `https://watch.<domain>`: Jellyfin over LAN, WireGuard, or NetBird VPN with Pocket ID OIDC and Quick Connect.
- `https://shoko.ops.<domain>` and `https://infinidysk.ops.<domain>`: Operator UIs behind management Gateway Pocket ID SSO (`infra-admin`) and LAN/VPN CIDR restrictions.
- Trigger an on-demand reconciler cycle via `POST http://anime-reconciler.streaming.svc:8080/sync` with `Authorization: Bearer $RECONCILER_API_TOKEN`.
- [streaming-postgres](postgres.yaml) (`infinidysk` and `reconciler` databases) archives WAL and daily backups through [encrypted-archive](encrypted-archive/) to R2 with daily PITR replay checks; [storage.yaml](storage.yaml) PVCs are snapshotted to R2 via Velero `volume-snapshots`.
