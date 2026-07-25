{ config, lib, ... }:
{
  users.funforgiven = {
    email = "admin@example.invalid";
    accounts.github = {
      username = "funforgiven";
      sshPublicKey = lib.removeSuffix "\n" (builtins.readFile ../../../secrets/github-ssh-key.pub);
    };
    inherit (config) home;
  };
}
