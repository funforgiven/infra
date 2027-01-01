_: {
  home.gui =
    {
      config,
      pkgs,
      ...
    }:
    {
      programs.mpv = {
        enable = true;

        scripts = [
          pkgs.mpvScripts.mpris
          pkgs.mpvScripts.thumbfast
          pkgs.mpvScripts.uosc
        ];

        config = {
          vo = "gpu-next";
          gpu-api = "vulkan";
          gpu-context = "waylandvk";
          hwdec = "auto-safe";

          # uosc renders the on-screen controls and borderless chrome.
          osc = "no";
          osd-bar = "no";
          border = "no";
          osd-font = "Rubik";

          keep-open = "yes";
          save-position-on-quit = "yes";
          audio-display = "embedded-first";
          cover-art-auto = "fuzzy";
          screenshot-directory = "${config.xdg.userDirs.pictures}/Screenshots";
        };

        scriptOpts = {
          thumbfast = {
            hwdec = "yes";
            network = "yes";
          };

          uosc = {
            border_radius = 8;
            timeline_style = "bar";
            top_bar = "no-border";
            top_bar_controls = "no";
          };
        };
      };
    };
}
