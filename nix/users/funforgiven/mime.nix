_: {
  home.gui =
    {
      config,
      lib,
      pkgs,
      ...
    }:
    let
      documentMimeTypes = [
        "application/epub+zip"
        "application/pdf"
        "application/postscript"
        "application/vnd.comicbook+zip"
        "application/vnd.comicbook-rar"
        "application/vnd.ms-xpsdocument"
        "application/x-mobipocket-ebook"
        "image/vnd.djvu"
      ];
      imageMimeTypes = [
        "image/avif"
        "image/bmp"
        "image/gif"
        "image/heif"
        "image/jpeg"
        "image/jxl"
        "image/openraster"
        "image/png"
        "image/svg+xml"
        "image/svg+xml-compressed"
        "image/tiff"
        "image/webp"
        "image/x-eps"
        "image/x-icns"
        "image/x-ico"
        "image/x-portable-bitmap"
        "image/x-portable-graymap"
        "image/x-portable-pixmap"
        "image/x-psd"
        "image/x-tga"
        "image/x-webp"
        "image/x-xbitmap"
        "image/x-xcf"
        "image/x-xpixmap"
      ];
      associate = desktopId: mimeTypes: lib.genAttrs mimeTypes (_: desktopId);
    in
    {
      xdg.mimeApps = {
        enable = true;

        defaultApplicationPackages = [
          config.programs.mpv.finalPackage
          pkgs.kdePackages.ark
        ];

        defaultApplications =
          associate "org.kde.okular.desktop" documentMimeTypes
          // associate "org.kde.gwenview.desktop" imageMimeTypes
          // {
            "application/json" = "dev.duxlabs.edit.desktop";
            "application/x-bittorrent" = "org.qbittorrent.qBittorrent.desktop";
            "application/x-shellscript" = "dev.duxlabs.edit.desktop";
            "application/x-zerosize" = "dev.duxlabs.edit.desktop";
            "application/xhtml+xml" = "firefox.desktop";
            "inode/directory" = "dev.duxlabs.files.desktop";
            "text/html" = "firefox.desktop";
            "text/markdown" = "dev.duxlabs.edit.desktop";
            "text/plain" = "dev.duxlabs.edit.desktop";
            "x-scheme-handler/http" = "firefox.desktop";
            "x-scheme-handler/https" = "firefox.desktop";
            "x-scheme-handler/magnet" = "org.qbittorrent.qBittorrent.desktop";
          };
      };
    };
}
