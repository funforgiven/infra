_: {
  perSystem =
    { pkgs, ... }:
    {
      packages = {
        inherit (pkgs)
          age
          attic-client
          sops
          ssh-to-age
          ;
      };
    };
}
