_: {
  perSystem.files.file."AGENTS.md".text = ''
    # Repository instructions

    ## Docs and validation

    - Read `README.md`, `docs/ARCHITECTURE.md`, `secrets/README.md`, and the nearest local `README.md` before changing a subsystem.
    - Run `nix fmt` and the matching validation checks from `README.md` (plus any relevant subsystem check under `components/nix/repository/`) for touched areas.

    ## Nix and generated files

    - Never hand-edit generated files (`AGENTS.md`, `flake.nix`, `.gitignore`, `README.md`, `LICENSE`, `THIRD_PARTY_NOTICES.md`, `.pre-commit-config.yaml`); edit their Nix sources under `components/nix/` and regenerate via `write-flake`, `write-files`, or `nix develop`.
    - `outputs.nix` auto-imports every `.nix` file under `components/nix/` as a flake-parts module via `import-tree`.
    - Nix flakes ignore untracked files; use `git add -N <path>` so new files evaluate without staging them.
    - Pass `--accept-flake-config` to `nix` commands; `abort-on-warn = true` treats Nix evaluation warnings as errors.

    ## Secrets

    - Never print or pass decrypted values in chat, logs, or CLI arguments, and never decrypt to tracked or predictable paths.
    - Edit encrypted files only with the pinned CLI (`nix run .#sops -- <path>`).
    - Run `nix run .#repository-secret-scan` before committing secret or config changes.
    - Follow `secrets/README.md` and `.sops.yaml` for procedures and recipient rules.

    ## Git

    - Work directly on `main` (no separate branches or worktrees needed).
    - Use Conventional Commits; check existing commits for naming and scope.
    - Inspect `git status` before staging; stage explicit paths for one cohesive scope and never stage or revert unrelated uncommitted changes.
    - Sign every commit (Flux verifies `main`) and keep history linear (rebase and fast-forward; no merge commits).
  '';
}
