{ lib, ... }:
let
  defaultLocale = "en_US.UTF-8";
in
{
  nixos.modules.funforgiven-locale = {
    i18n = {
      defaultLocale = lib.mkDefault defaultLocale;
      supportedLocales = lib.mkDefault [
        "${defaultLocale}/UTF-8"
      ];
    };
  };
}
