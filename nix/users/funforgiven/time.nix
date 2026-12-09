{ lib, ... }:
{
  nixos.modules.funforgiven-time = {
    time.timeZone = lib.mkDefault "UTC";
  };
}
