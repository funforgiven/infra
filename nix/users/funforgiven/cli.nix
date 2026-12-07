_: {
  home.base =
    { pkgs, ... }:
    {
      home.packages = [
        pkgs.dust
        pkgs.exiftool
        pkgs.ffmpeg
        pkgs.file
        pkgs.imagemagick
        pkgs.jq
        pkgs.lsof
        pkgs.mediainfo
        pkgs.tree
        pkgs.yt-dlp
      ];

      programs = {
        bat.enable = true;

        btop = {
          enable = true;
          settings = {
            rounded_corners = true;
            vim_keys = true;
          };
        };

        eza = {
          enable = true;
          enableFishIntegration = true;
          extraOptions = [
            "--group-directories-first"
            "--header"
          ];
          git = true;
          icons = "auto";
        };

        fzf = {
          enable = true;
          enableFishIntegration = true;
          defaultCommand = "fd --type f --hidden --exclude .git";
          fileWidget.command = "fd --type f --hidden --exclude .git";
          changeDirWidget.command = "fd --type d --hidden --exclude .git";
        };

        zoxide = {
          enable = true;
          enableFishIntegration = true;
        };
      };
    };
}
