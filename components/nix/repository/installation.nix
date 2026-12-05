{ inputs, ... }:
{
  perSystem = { pkgs, system, ... }: {
    packages.nixos-anywhere =
      inputs.nixos-anywhere.packages.${system}.nixos-anywhere.overrideAttrs
        (old: {
          # OpenSSH uses the first value for each option. Upstream's sshArgs
          # precede --ssh-option on every connection, including the extra-files copy.
          postPatch = (old.postPatch or "") + ''
            substituteInPlace src/nixos-anywhere.sh \
              --replace-fail '"-o" "UserKnownHostsFile=/dev/null" "-o" "StrictHostKeyChecking=no"' \
                '"-o" "StrictHostKeyChecking=yes" "-o" "KexAlgorithms=mlkem768x25519-sha256,sntrup761x25519-sha512,sntrup761x25519-sha512@openssh.com"'
          '';
        });
    packages.disko = inputs.disko.packages.${system}.disko.override {
      # Upstream still uses the deprecated stdenv.isDarwin accessor.
      stdenv = pkgs.stdenv // {
        inherit (pkgs.stdenv.hostPlatform) isDarwin;
      };
    };
  };
}
