_: {
  dendritic.nixpkgs.allowUnfreePackages = [
    "chatgpt"
    "discord"
    "discord-unwrapped"
    "r2modman"
    "unrar"
  ];

  home.gui =
    { pkgs, ... }:
    {
      home.packages = [
        pkgs._7zz
        pkgs.chatgpt
        pkgs.discord
        pkgs.element-desktop
        pkgs.fastfetch
        pkgs.hayase
        pkgs.kdePackages.ark
        pkgs.kdePackages.dolphin
        pkgs.kdePackages.dolphin-plugins
        pkgs.kdePackages.ffmpegthumbs
        pkgs.kdePackages.filelight
        pkgs.kdePackages.gwenview
        pkgs.kdePackages.kdegraphics-thumbnailers
        pkgs.kdePackages.kimageformats
        pkgs.kdePackages.kio-admin
        pkgs.kdePackages.kio-extras
        pkgs.kdePackages.kio-fuse
        pkgs.kdePackages.okular
        pkgs.kdePackages.qtimageformats
        pkgs.mission-center
        pkgs.pavucontrol
        pkgs.qalculate-qt
        pkgs.qbittorrent
        pkgs.r2modman
        pkgs.satty
        pkgs.streamrip
        pkgs.telegram-desktop
        pkgs.ungoogled-chromium
        pkgs.unrar
        pkgs.unzip
        pkgs.zip
      ];
    };
}
