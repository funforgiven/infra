_:
let
  cornerRadius = 16.0;
in
{
  home.gui = {
    wayland.windowManager.niri.settings = {
      layout = {
        gaps = 4;
        background-color = "transparent";
        fullscreen-backdrop-color = "transparent";
        focus-ring.off = { };
        border = {
          on = { };
          width = 2;
        };
      };

      recent-windows.highlight.corner-radius = cornerRadius;

      _children = [
        {
          window-rule = {
            geometry-corner-radius._args = [
              cornerRadius
              cornerRadius
              cornerRadius
              cornerRadius
            ];
            clip-to-geometry = true;
            tiled-state = true;
            draw-border-with-background = false;
          };
        }
      ];
    };
  };
}
