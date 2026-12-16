# Music library

Upload complete albums through the SFTPGo web client with Pocket ID. Keep
provider and payment credentials on the workstation. Avoid long gaps between
tracks. After two quiet minutes, [preservation](scripts/originals.py) moves
the batch outside the inbox and verifies a byte-for-byte copy in
`originals/<SHA-256>` before tagging. Leave `.beets-pending` intact on
failure. At the [originals limit](beets.yaml), imports pause before tagging.
Check the pending batch, available capacity and a verified off-site copy
before changing the limit. An older importer cannot resume pending batches.

[Beets](scripts/import.sh) owns the library. Review retained quarantine for
duplicates, unmatched albums and [excluded versions](scripts/quarantine-live.py).
Use Picard for ambiguous releases. Before replacing existing audio, compare
decoded PCM, missing tags and artwork. Verify that a small test album scans in
[Navidrome](navidrome.yaml) and a repeat upload goes to quarantine. Keep the
music mount read-only. Check both library and quarantine in an
[isolated restore](../../infrastructure/velero/schedules/README.md#isolated-media-restore).

For plugin upgrades, update the [recipe](plugins/Dockerfile) first. Argo
builds it in Harbor. Verify the package and notices, then pin the digest in
[Navidrome](navidrome.yaml) with the matching [checksums](scripts/plugins.sha256).
Cached images work offline. Restore Harbor before scheduling on an uncached node.

## Accounts and scrobbling

Create the first Navidrome administrator through one-time setup. Connect
ListenBrainz per user. Keep its tokens and Navidrome's encryption key with
the matching database backup. Navidrome owns plays, stars and playlists.
[Multi-Scrobbler](koito-sync.yaml) copies listens from ListenBrainz to Koito.
Keep outgoing relay disabled to avoid loops. SFTPGo's local admin is for
emergency inspection only. See also [Discord onboarding](MUSE.md).

From the private root, forward Koito to loopback.

```sh
nix run .#cluster-access --accept-flake-config -- cluster -- kubectl -n media port-forward service/koito 4110:4110
```

Open <http://127.0.0.1:4110> with the administrator credential in
`koito.sops.yaml`. Keep the original ListenBrainz ZIP in `/data/archives` on
`koito-data`. For reimport, convert whole-second `listened_at` values to JSON
integers in a separate copy of `listens/*.jsonl`. Compare the authenticated
export by timestamp and recording identity.

## AudioMuse startup recovery

The pinned AudioMuse 3.4.0 setup bootstrap can persist its internal
`TASK_STATUS_LIVE` and `TASK_STATUS_TERMINAL` tuples in `app_config`. Its
`SetupManager.cast_value` does not deserialize tuples. After a restart this
can generate invalid queue SQL by treating each character as a status.

If this recurs, verify the image, traceback and both exact values first. The
malformed rows are `('NEW', 'RUNNING')` and `('SUCCESS', 'FAIL', 'REVOKED')`;
delete only those overrides in a transaction so the pinned code's defaults
apply, and require a successful `/api/health` response. Do not clear
`app_config` or change task-status data. A setup operation that writes all
defaults may recreate the overrides; inspect the upstream tuple serialization
before treating an upgrade as a fix.
