{ config, ... }:
{
  users.funforgiven = {
    email = "admin@example.invalid";
    accounts.github.username = "funforgiven";
    inherit (config) home;
  };
}
