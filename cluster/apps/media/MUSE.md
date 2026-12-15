# Discord music with Muse

Keep [one bot](discord-music.yaml) per identity and SQLite database.
Require [DAVE](https://docs.discord.com/developers/topics/voice-connections#end-to-end-encryption-dave-protocol)
on image or voice upgrades. REST readiness cannot verify voice or extraction.

## YouTube policy and reliability boundary

Muse uses the YouTube Data API for search and metadata, then uses `yt-dlp` to
resolve and extract playable audio. The API key does not authorize that
extraction. This behavior is not an official YouTube playback path and may
conflict with the [YouTube Terms of Service](https://www.youtube.com/t/terms)
and the
[YouTube API Services Developer Policies](https://developers.google.com/youtube/terms/developer-policies),
including their restrictions on downloading or caching audiovisual content,
separating audio, background playback, and retrieving content outside the
YouTube API Services. Operate it only for content you are entitled to play and
only after accepting the policy, account, and legal risk.

Extraction is inherently fragile. YouTube can change signatures, require a new
JavaScript challenge implementation, rate-limit the cluster egress address, or
gate media by account, age, region, or bot-detection checks. A healthy pod and a
valid Data API key therefore do not guarantee that a track will play. A pinned
refresh image makes changes reviewable, but it also means extractor fixes
require a reviewed image update.

This deployment deliberately has **no cookie support**. Do not export, enroll,
mount, or add a runtime contract for browser or YouTube account cookies, and do
not set `YT_DLP_COOKIES_PATH`. Login-gated and age-restricted media is expected
to fail. Cookies would be reusable account credentials and would not remove the
policy or reliability risk.

## Create the Discord application

Use the [Discord Developer Portal](https://discord.com/developers/applications)
while signed in as the account that will own this private bot:

1. Create a new application named `Muse` or another unambiguous server-local
   name. Record the application ID as non-secret inventory.
2. On **Bot**, create the bot user if Discord has not already done so. Keep a
   private, single-server bot non-public when the portal offers that setting.
3. Leave all **Privileged Gateway Intents** disabled: **Presence Intent**,
   **Server Members Intent**, and **Message Content Intent**. Muse 2.11.7 uses
   guild, reaction, and voice-state events plus application commands; none is a
   privileged intent.
4. On **Installation**, support **Guild Install** only. Do not enable User
   Install. Set **Install Link** to **None**: Discord does not allow a private
   application to have a default authorization link.
5. Open **OAuth2** > **URL Generator**. Select the `applications.commands` and
   `bot` scopes and, if Discord shows an integration-type choice, select
   **Guild Install**. Give the bot only these permissions:

   - **View Channels** (`VIEW_CHANNEL`);
   - **Send Messages**;
   - **Embed Links**;
   - **Connect**;
   - **Speak**;
   - **Use Voice Activity** (`USE_VAD`).

   The equivalent permission integer is `36719616`. Do not grant
   **Administrator**, moderation, role-management, message-history, member, or
   presence permissions.
6. Retain the generated OAuth2 authorization URL for the eventual owner-only
   install, but do not post it publicly. Because the bot is private, the
   application owner must authorize it while using an account that also has
   **Manage Server** in the target guild.
7. Transfer the bot token privately into the deployment's encrypted
   `cluster/apps/media/runtime.sops.yaml` (`discord-music-runtime`,
   `DISCORD_TOKEN`). Use the pinned SOPS editor and no plaintext staging files.
8. Enable YouTube Data API v3 in a dedicated Google project. Restrict the API
   key to that API and enroll it as `YOUTUBE_API_KEY` in the same Secret.
   Restrict source IP only with stable egress. Monitor quota. Keep user
   sessions, browser cookies and OAuth user credentials out of the cluster.

## Install and verify

Wait for Flux to reconcile the encrypted credentials and one ready replica.
Check registration without copying logs containing media or guild details.

1. As the application owner, open the saved URL from **OAuth2** > **URL
   Generator**, choose **Add to Server**, and select the intended server. The
   approving account must also have **Manage Server** in that guild.
2. On the authorization screen, re-check the `bot` and
   `applications.commands` scopes and the six permissions above. Reject the
   install if **Administrator** or any additional permission appears.
3. Confirm Muse appears online. Its guild-owner DM is informational and may be
   hidden by Discord privacy settings; it is not an activation secret or health
   check.
4. In the intended text channel, run `/config get`. Only a member with
   **Manage Server** can use this configuration command.
5. Join an allowed voice channel and run `/play` with a small YouTube URL or
   search for content you are authorized to play. Confirm Muse joins the same
   channel, produces audible audio, and responds in the intended text channel.
6. Run `/disconnect`, then confirm it leaves and that no second pod or bot
   session appears.
7. Confirm the bot cannot view unrelated private channels, join disallowed
   voice channels, manage roles or messages, or read message content.

A successful `/config get` verifies Discord command registration but not the
YouTube extractor. A successful `/play` is required after initial enrollment
and after every image, Discord voice-library, or extractor refresh.

## Backup and recovery

For Muse, Velero backs up only the persistent `data` volume. Before its
filesystem copy, a pod hook uses SQLite's online backup API to create
`/data/recovery/db.sqlite`, verifies that copy with `PRAGMA quick_check`, sets
mode `0600`, and replaces the prior recovery copy atomically. A failed hook or
integrity check fails the backup. The live database remains available while the
consistent recovery copy is created.

The `/data/cache` and 1 GiB `/tmp` mounts are bounded ephemeral volumes and are
not backed up. A restored cache starts empty and repopulates on demand; it must
never be treated as application data or a recovery source.

Test a recovery point through the
[isolated media restore procedure](../../infrastructure/velero/schedules/README.md#isolated-media-restore).
Keep the restored namespace deny-all and do not allow a restored Muse pod to
connect with the production token: two active sessions would compete for one
bot identity. Verify the restored `/data/recovery/db.sqlite` read-only with
SQLite's integrity check before accepting it. For live recovery, stop the sole
Muse replica before replacing database state, use the verified recovery copy
rather than the concurrently changing live database file, and bring back
exactly one replica. Do not copy over an open SQLite database.

## Rotate or revoke credentials

Update the SOPS source and wait for the Secret's resource version to change
before restarting the Deployment to reload its environment. Discord token
reset immediately invalidates the old token. Expect downtime, then retest
`/config get` and voice without reinstalling the bot. For YouTube, create
and restrict the replacement first, verify playback and revoke the previous
key. Re-encrypting a file alone leaves provider credentials valid.
