# Repository instructions

## Docs and validation

- Read `README.md`, `docs/ARCHITECTURE.md`, and the nearest local `README.md` before changing a subsystem.
- Run `nix fmt` and the matching validation checks from `README.md` (plus any co-located subsystem checks under `nix/`) for touched areas.

## Public vs. private boundary

- This public repository is owner- and host-agnostic. Never commit SOPS secrets, public keys, personal domains/emails, WAN IPs, Wi-Fi SSIDs/MACs, or concrete host-to-hardware bindings here; those belong in the companion private deployment repo (`infra-private`).
- Run `nix run .#repository-secret-scan --accept-flake-config` before committing to enforce both `gitleaks` and privacy-pattern guards.

## Security and post-quantum posture

- Default to the strongest supported security and post-quantum/hybrid cryptography across transport, authentication, storage, backups, and state; never weaken existing hardening or re-introduce classical-only or unencrypted fallbacks without explicit approval.
- Preserve the enforced baseline: TLS 1.3 with `X25519MLKEM768` (strict on private/management Envoy Gateways and Watchdog; keep Gateway certificates non-overlapping when mixing TLS policies or HTTP/2 `alpnProtocols`), NetBird strict ML-KEM (`NB_ENABLE_PQ_MLKEM=true`, `NB_PQ_MLKEM_STRICT=true`), Cilium IPsec, Ceph `msgr2 secure`, SSH `mlkem768x25519-sha256` + `ssh-mldsa44-ed25519` on managed Linux hosts, client-side encrypted offsite backups (`rclone crypt`, Kopia, Restic), and enforced OpenTofu state encryption (`tofu/mail-gcp`).
- Keep `cert-manager` internal CAs on ECDSA P-256 until Envoy/BoringSSL supports ML-DSA X.509 certificates.

## Declarative and pull-first architecture

- Favor declarative, pull-reconciled infrastructure over imperative scripts or manual pushes; merging to `main` should converge hosts, cluster workloads, and cloud resources automatically without workstation steps (core physical networking is the intentional manual exception).
- Avoid adding bespoke Python/shell installers, reconcilers, or wrappers when declarative manifests, NixOS/OpenTofu modules, baked OCI images, or standard upstream CLIs can express the same state.

## Nix and generated files

- Never hand-edit generated files (`AGENTS.md`, `flake.nix`, `.gitignore`, `README.md`, `LICENSE`, `THIRD_PARTY_NOTICES.md`, `.pre-commit-config.yaml`); edit their Nix sources under `nix/` and regenerate via `write-flake`, `write-files`, or `nix develop`.
- `outputs.nix` auto-imports every `.nix` file under `nix/` (except paths prefixed with `_`) into `flakeModules.default` via `import-tree`, and loads public-only fixture hosts and repo generators from `nix/_public/`.
- Nix flakes ignore untracked files; use `git add -N <path>` so new files evaluate without staging them.
- Pass `--accept-flake-config` to `nix` commands; `abort-on-warn = true` treats Nix evaluation warnings as errors.

## Git

- Work directly on `main` (no separate branches or worktrees needed).
- Use Conventional Commits; check existing commits for naming and scope.
- Inspect `git status` before staging; stage explicit paths for one cohesive scope and never stage or revert unrelated uncommitted changes.
- Keep history linear (rebase/squash via PRs; no merge commits).
