{
  modulesPath,
  ...
}:
{
  imports = [
    "${modulesPath}/virtualisation/google-compute-image.nix"
    ./_runtime.nix
  ];

  system.stateVersion = "26.05";
  documentation.enable = false;

  virtualisation = {
    diskSize = 4096;
    googleComputeImage = {
      efi = true;
      compressionLevel = 6;
    };
  };

  services.mailGcp.enable = true;
}
