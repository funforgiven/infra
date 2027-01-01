_: {
  dendritic.nixpkgs.allowUnfreePackages = [
    "chatgpt"
    "chatgpt-primary-runtime"
    "r2modman"
    "unrar"
  ];

  home.gui =
    { lib, pkgs, ... }:
    {
      # The shared session opts Chromium apps into native Wayland. ChatGPT's
      # experimental backend can keep serving its own stale clipboard selection.
      xdg.dataFile."applications/chatgpt.desktop".source = pkgs.runCommand "chatgpt.desktop" { } ''
        substitute ${pkgs.chatgpt}/share/applications/chatgpt.desktop "$out" \
          --replace-fail 'Exec=chatgpt ' 'Exec=${lib.getExe pkgs.chatgpt} --ozone-platform=x11 '
      '';

      home.packages = [
        pkgs._7zz
        pkgs.chatgpt
        pkgs.discord-phoenix
        pkgs.element-desktop
        pkgs.fastfetch
        pkgs.hayase
        pkgs.kdePackages.ark
        pkgs.kdePackages.filelight
        pkgs.kdePackages.gwenview
        pkgs.kdePackages.kimageformats
        pkgs.kdePackages.okular
        pkgs.kdePackages.qtimageformats
        pkgs.qalculate-qt
        pkgs.qbittorrent
        pkgs.r2modman
        pkgs.rustdesk-flutter
        pkgs.streamrip
        pkgs.telegram-desktop
        pkgs.ungoogled-chromium
        pkgs.unrar
        pkgs.unzip
        pkgs.zip
      ];
    };
}
