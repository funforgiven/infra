_: {
  nixos.modules.niri-portals =
    {
      config,
      lib,
      pkgs,
      ...
    }:
    {
      programs.fuse.enable = true;

      assertions = [
        {
          assertion = config.programs.fuse.enable;
          message = "The desktop portal feature requires the NixOS FUSE wrappers.";
        }
      ];

      xdg.portal = {
        enable = true;
        xdgOpenUsePortal = true;
        extraPortals = [
          pkgs.xdg-desktop-portal-gtk
        ];
        config.niri = {
          default = lib.mkForce [ "gtk" ];
          "org.freedesktop.impl.portal.FileChooser" = lib.mkForce [ "dfiles" ];
          "org.freedesktop.impl.portal.GlobalShortcuts" = lib.mkForce [ "gnome" ];
          "org.freedesktop.impl.portal.Notification" = lib.mkForce [ "gtk" ];
          "org.freedesktop.impl.portal.ScreenCast" = lib.mkForce [ "gnome" ];
          "org.freedesktop.impl.portal.Screenshot" = lib.mkForce [ "gnome" ];
          "org.freedesktop.impl.portal.Secret" = lib.mkForce [ "gnome-keyring" ];
        };
      };
    };
}
