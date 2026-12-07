inputs:
let
  evaluation = inputs.flake-parts.lib.evalFlakeModule { inherit inputs; } {
    imports = [ (inputs.import-tree ./nix) ];
  };
in
evaluation.config.processedFlake
