# Gaming on the workstation

## LSRO Legion, phBot and Manager

Download the game client after signing in to [LSRO Legion](https://lsro.eu/?page=download).
Extract it into `~/Games/lsro/drive_c/Legion` and open **LSRO Legion** (or run
`lsro`) to patch the client. The launcher looks for `Silkroad.exe` there.
For a different location or launcher name, run `lsro "/path/to/launcher.exe"`
once to remember it. The standalone game opens in its own tiled Wine desktop.

Review the terms on the [phBot download page](https://phbot.org/en/download/).
Open **phBot** (or run `phbot`) and select the official **Testing** release
ZIP for private servers. The launcher extracts the program into the user's
Windows Programs folder. The Windows installer is also selectable.
Sign in to ProjectHax, choose **Private Server**, and point **Path** at
the patched client folder containing `Media.pk2` under `C:\Legion`. Use the
server name shown by the game. [phBot setup guide](https://guide.phbot.org/initial-startup)

Open **phBot Manager** (or run `phbot-manager`) to manage accounts.
Its launcher accepts the official Manager release ZIP. The bot and Manager
use Wine's native Wayland driver and the primary display DPI. phBot starts with
a 12-point font. Niri opens the Legion, phBot and Manager windows in
scrolling columns.

Select the Legion server, copy your password, click the game's password
field, and press **Ctrl+V**. Inside the game this types clipboard text into
the focused login field. **Super+Ctrl+V** also works.

All three launchers use the same Wine prefix and install the Visual C++ 2013
and v14 runtimes on first use. Gamescope gives Legion a single 2048×1200 display
in a 1440×844 scrolling window. Opening LSRO Legion again focuses that window.
The dedicated Wine build provides
`GetPointerPenInfoHistory` and reports unsupported frame skipping through
`SkipPointerFrameMessages`, which phBot's Qt interface imports at startup.

## World of Warcraft

`nix/workstation/gaming/battle-net/default.nix` declares the shared UMU/Proton-CachyOS prefix,
the `battlenet` and `wow-forever` launchers, and the Forever addon profile.
`nix/packages/proton-cachyos.nix` pins the official x86_64 SLR
release and its hash. Installation, Battle.net and WoW Forever all use
that runner in `~/Games/world-of-warcraft`. Close Battle.net and WoW
before applying a generation that changes Proton. Run `battlenet` to
install or open Battle.net, `battlenet install` to rerun its installer,
and `wow-forever` to launch the installed game directly.

The instawow profile and direct-game shortcuts are inspired by
[battlenet-umu](https://github.com/jacobjdowning/battlenet-umu), implemented
locally without adding its flake. Two pinned upstream instawow patches
add Forever support to the Nixpkgs package.

The launcher declares browser hardware acceleration off after a CEF
device-loss freeze coincided with an NVIDIA Xid 32 error. Before launch it
merges that setting into Battle.net's private config, preserving login
state and other preferences. It does not rewrite a running launcher's
config. WoW uses its own graphics settings.

Battle.net and its installer also pass `--in-process-gpu`, following
[CachyOS's native Wayland workaround](https://github.com/CachyOS/proton-cachyos#proton-wayland-quirks)
for blank white CEF windows in Proton 11. The direct WoW Forever launcher
does not pass browser arguments.

The shared prefix sets Wine Explorer's `ShowSystray` to `0`, hiding its
standalone tray window on native Wayland. Battle.net stays accessible
through its regular window and desktop launcher.

The declared addons are What's Training?, Questie, Dungeon Quests Forever,
Auctionator, OpenMap, OneCast, HealKit, Keep or Toss: Forever,
EllesmereUI, and Forever Graphics Enhancer.
`nix/workstation/gaming/battle-net/addons.lock.json` records exact release versions,
public archive URLs, SHA-256 hashes and addon folders. Nix verifies and
builds these archives, including QuestieDB, QuestieTrace, and the bundled
EllesmereUI modules.
Home Manager links the declared folders into `_forever_/Interface/AddOns`.
Rebuilds and rollbacks use the locked contents. Close WoW before activating
a changed generation. Game preferences and character settings remain in
`WTF`; Battle.net continues to manage the game client.

To update an addon, resolve its Forever release with instawow or the
publisher's release page, review the version, and update its lock entry.
Hash the exact public archive with `nix store prefetch-file --json URL`.
Keep every required addon folder in the lock. Rebuild to apply the reviewed
changes; there is no background updater changing the live addon tree.

The instawow `forever` profile uses `forever_classic` and a disposable
directory under `~/.cache/instawow/forever`, so exploration cannot alter
the Nix-managed game directory. API credentials support CurseForge
discovery and optional GitHub authentication. Public pinned archive
downloads do not require these credentials.

Put the CurseForge key in the ignored mode-0600 intake file
`secrets/INSTAWOW_CURSEFORGE_API_KEY.key`, then enroll it:

```sh
nix run .#enroll-wow-addon-credentials --accept-flake-config -- --from-file
```

Enrollment encrypts the credential into `secrets/workstation/instawow.json`, verifies
decryption, and only then clears the intake file. An optional GitHub token
uses `secrets/INSTAWOW_GITHUB_TOKEN.key` and the same command with `github`
before `--from-file`. Without `--from-file`, enrollment prompts privately.
Apply the host configuration after enrollment or rotation. sops-nix
deploys the JSON as a private runtime file, and Home Manager manages
`~/.config/instawow/config.access_tokens.json` as a link to it. The initial
encrypted document has null providers until real credentials are enrolled.

Validate the locked addon bundle and credential enrollment with:

```sh
nix build .#checks.x86_64-linux.wow-addons .#checks.x86_64-linux.wow-addon-credentials --no-link --accept-flake-config
```
