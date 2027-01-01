_: {
  home.gui =
    {
      config,
      lib,
      pkgs,
      ...
    }:
    let
      initialGtkSettings = pkgs.writeText "gtk-initial-settings.ini" ''
        [Settings]
        gtk-application-prefer-dark-theme=1
        gtk-cursor-theme-name=Adwaita
        gtk-cursor-theme-size=24
        gtk-font-name=Rubik 11
      '';
    in
    {
      fonts.fontconfig = {
        enable = true;
        defaultFonts = {
          serif = [ "DejaVu Serif" ];
          sansSerif = [ "Rubik" ];
          monospace = [ "JetBrains Mono" ];
          emoji = [ "Noto Color Emoji" ];
        };
      };

      home.packages = [ pkgs.adwaita-icon-theme ];

      home.pointerCursor = {
        enable = true;
        name = "Adwaita";
        package = pkgs.adwaita-icon-theme;
        size = 24;
        gtk.enable = false;
        x11.enable = true;
      };

      xdg.configFile = {
        "gtk-3.0/gtk.css".text = ''
          @import url("dank-colors.css");
        '';
        "gtk-4.0/gtk.css".text = ''
          @import url("dank-colors.css");
        '';
      };

      # Seed writable GTK settings.ini so DMS can update gtk-icon-theme-name
      # dynamically for its built-in dux-icons theme without colliding with
      # read-only Home Manager symlinks.
      home.activation.seedGtkSettings = lib.hm.dag.entryAfter [ "writeBoundary" ] ''
        for dir in gtk-3.0 gtk-4.0; do
          mkdir -p "${config.xdg.configHome}/$dir"
          if [ ! -e "${config.xdg.configHome}/$dir/settings.ini" ]; then
            install -m 0644 ${initialGtkSettings} "${config.xdg.configHome}/$dir/settings.ini"
          fi
        done
      '';

      dconf.settings."org/gnome/desktop/interface" = {
        color-scheme = "prefer-dark";
        cursor-theme = "Adwaita";
        cursor-size = 24;
        font-name = "Rubik 11";
      };
    };
}
