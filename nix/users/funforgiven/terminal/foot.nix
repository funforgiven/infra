_: {
  home.gui =
    { config, ... }:
    {
      home.sessionVariables.TERMINAL = "foot";

      programs.foot = {
        enable = true;
        settings = {
          main = {
            term = "xterm-256color";
            font = "JetBrains Mono:size=11";
            pad = "8x8";
            include = "${config.xdg.configHome}/foot/dank-colors.ini";
          };
          colors-dark.alpha = 0.96;
          scrollback.lines = 10000;
        };
      };

      xdg.terminal-exec = {
        enable = true;
        settings.default = [ "foot.desktop" ];
      };
    };
}
