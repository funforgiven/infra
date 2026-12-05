{ config, lib, ... }:
{
  users.funforgiven = {
    email = "admin@example.invalid";
    accounts.github = {
      username = "funforgiven";
      sshPublicKey = lib.removeSuffix "\n" (builtins.readFile ../../../secrets/github-login.pub);
    };
    inherit (config) home;
  };
}
