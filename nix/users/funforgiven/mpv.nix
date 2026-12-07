_: {
  home.gui =
    {
      config,
      lib,
      pkgs,
      ...
    }:
    let
      colors = config.dendritic.materialYou.colors;
      hex = name: lib.removePrefix "#" colors.${name};
    in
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
          osd-font = config.stylix.fonts.sansSerif.name;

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
            color = lib.concatStringsSep "," [
              "foreground=${hex "primary"}"
              "foreground_text=${hex "on_primary"}"
              "background=${hex "surface"}"
              "background_text=${hex "on_surface"}"
              "curtain=${hex "surface_container_lowest"}"
              "success=${hex "tertiary"}"
              "error=${hex "error"}"
            ];
            timeline_style = "bar";
            top_bar = "no-border";
            top_bar_controls = "no";
          };
        };
      };
    };
}
