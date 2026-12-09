{ config, lib, ... }:
{
  users.funforgiven = {
    email = lib.mkDefault "user@example.invalid";
    accounts.github = {
      username = lib.mkDefault "funforgiven";
      sshPublicKey = lib.mkDefault "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIExamplePlaceholderPublicKey";
    };
    inherit (config) home;
  };
}
