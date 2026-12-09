{ config, lib, ... }:
{
  options.dendritic.input = {
    physicalXkbLayout = lib.mkOption {
      type = lib.types.singleLineStr;
      default = "us";
      description = "Keyboard layout used by NixOS and Niri.";
    };

    consoleKeyMap = lib.mkOption {
      type = lib.types.singleLineStr;
      default = "us";
      description = "Virtual console keymap used by NixOS.";
    };

    fcitxGroupName = lib.mkOption {
      type = lib.types.singleLineStr;
      default = "Primary or Japanese";
      description = "Fcitx5 input-method group name.";
    };
  };

  config = {
    nixos.modules.funforgiven-input = {
      hardware.keyboard.qmk.enable = true;

      services = {
        libinput.enable = true;
        xserver.xkb.layout = config.dendritic.input.physicalXkbLayout;
      };

      console.keyMap = config.dendritic.input.consoleKeyMap;
    };
  };
}
