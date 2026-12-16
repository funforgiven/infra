# Streaming stack

[AIOStreams](aiostreams.yaml) serves direct-play TorBox CDN streams (HTTP 307 redirects) through its built-in Jellyfin server and WebGPU player (`/jellyfin`, `/jellyfin/web`) with self-hosted [Comet](comet.yaml) and [AIOMetadata](aiometadata.yaml) over cluster-internal services.

## Operator access and internal companions

- Open `https://watch.<domain>/dashboard` over LAN, WireGuard, or NetBird VPN and sign in via Pocket ID (`infra-admin`).
- Public WAN routes in [routes.yaml](routes.yaml) expose only viewer endpoints and leave `/dashboard`, `/configure`, `/stremio`, and `/api/v1/auth` unrouted.
- To reach Comet or AIOMetadata setup pages, forward them from `infra-private`:

```sh
nix run .#cluster-access --accept-flake-config -- cluster -- kubectl -n streaming port-forward service/aiometadata 3232:3232
nix run .#cluster-access --accept-flake-config -- cluster -- kubectl -n streaming port-forward service/comet 8000:8000
```

- AIOStreams pins `COMET_URL` to `http://comet.streaming.svc.cluster.local:8000`, hard-blocks `p2p,usenet,stremio-usenet` via `DISABLED_STREAM_TYPES`, reads `FORCED_SERVICE_CREDENTIALS` (`torbox.apiKey=...`), `TMDB_API_KEY`, and `TMDB_ACCESS_TOKEN` from `streaming-runtime`, and ships declarative Owner and Friend profile templates in [templates.yaml](templates.yaml) (`homelab.owner`, `homelab.friend`).
- AIOMetadata reads `BUILT_IN_TMDB_API_KEY` from `streaming-runtime` (`TMDB_API_KEY`) server-side without exposing it on `/api/config`.
- Connect internal AIOMetadata manifests inside AIOStreams using `http://aiometadata.streaming.svc.cluster.local:3232/...`.

## Profile policy and backups

- Keep both owner and friends' profiles on **cached TorBox torrents only** (hiding uncached torrents everywhere to avoid first-fetcher DMCA strike risk and active slot contention).
- Enable SeaDex + TsukiHime (built-in) for anime ranking/matching, OpenSubtitles v3 for subtitles, Failover / Cross-Type Failover / Merge & Harvest, and a `tv-safe` Variant matching LG webOS and Samsung Tizen user agents plus Quick Filters.
- Use dedicated `/jellyfin/u/<alias>` profile URLs with 6+ digit PINs for outside-household friends, put a PIN on the owner profile, and approve TVs via Quick Connect from the operator UI.
- `streaming-postgres` (`aiostreams` and `aiometadata` databases) archives WAL and daily backups through [encrypted-archive](encrypted-archive/) to R2 with daily PITR replay checks. Preserve `AIOSTREAMS_SECRET_KEY` in `streaming-runtime` alongside the archive keys; encrypted AIOStreams configs cannot be decrypted without it. `comet-postgres` is an unarchived re-scrapable cache.
