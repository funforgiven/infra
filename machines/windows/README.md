# Windows peer host

Optional wired Windows peer host on the trusted client VLAN.
Verify the Windows OpenSSH host key from the local console (or IP-KVM) and record it in `infra-private/machines/ssh-host-keys.json` before WireGuard enrollment. Live tunnel addresses, interface names, public keys, and host-specific commissioning records are maintained in `infra-private/machines/windows/README.md` and `infra-private/nix/workstation/`.

## Workstation SSH over WireGuard

`manage-wireguard.py` manages a scoped WireGuard link from the workstation to a Windows peer for outbound TCP 22 only:

- Each side routes only the other peer's inner `/32` tunnel address.
- A dedicated nftables table and exact-source UDP accept rule restrict tunnel handshakes to the configured peer address, uplink interface, and port (injected via Nix `replaceVars` from the private deployment repo).
- Forwarding and all non-SSH tunnel traffic are dropped.
- The workstation decrypts its private key and pair PSK from SOPS into an anonymous `memfd_create` descriptor when bringing the interface up; no plaintext key is written to disk.

## Windows and WSL setup

1. Run [configure-windows.ps1](configure-windows.ps1) after checking its host guard as a local administrator to apply always-on balanced power and privacy settings (`-VerifyOnly` checks compliance).
2. Install WSL2 and Ubuntu LTS (`wsl --install --no-distribution --web-download`, then `wsl --install -d Ubuntu --web-download`).
3. Run `prepare-workspace.ps1` alongside `prepare-ubuntu.sh` and `wallpaper.png` to install Git, Ubuntu's Nix daemon, and verify the repository development shell.
4. Keep Windows and WSL data disposable; store recovery credentials only in SOPS-encrypted escrow files inside `infra-private`.
