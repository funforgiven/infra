{ lib, ... }:
{
  dendritic.nixpkgs.allowUnfreePackages = [
    "discord-phoenix"
    "discord-phoenix-unwrapped"
  ];

  perSystem =
    { pkgs, ... }:
    {
      packages = lib.optionalAttrs (lib.meta.availableOn pkgs.stdenv.hostPlatform pkgs.discord-phoenix) {
        inherit (pkgs) discord-phoenix;
      };
    };

  dendritic.nixpkgs.overlays = [
    (final: _prev: {
      discord-phoenix = final.callPackage (
        {
          lib,
          stdenv,
          fetchurl,
          buildFHSEnv,
          brotli,
          makeDesktopItem,
          makeShellWrapper,
          addDriverRunpath,
          alsa-lib,
          at-spi2-atk,
          at-spi2-core,
          atk,
          cairo,
          cups,
          curl,
          dbus,
          dconf,
          expat,
          fontconfig,
          freetype,
          gdk-pixbuf,
          glib,
          glib-networking,
          gsettings-desktop-schemas,
          gst_all_1,
          gtk3,
          krb5,
          libappindicator,
          libcxx,
          libdbusmenu,
          libdrm,
          libgbm,
          libglvnd,
          libnotify,
          libpulseaudio,
          libuuid,
          libva,
          libx11,
          libxcb,
          libxcomposite,
          libxcursor,
          libxdamage,
          libxext,
          libxfixes,
          libxi,
          libxkbcommon,
          libxrandr,
          libxrender,
          libxscrnsaver,
          libxshmfence,
          libxtst,
          mesa,
          nspr,
          nss,
          openssl,
          pango,
          pciutils,
          pipewire,
          shared-mime-info,
          speechd-minimal,
          systemdLibs,
          tzdata,
          vulkan-loader,
          wayland,
          xdg-utils,
          xkeyboard-config,
          zenity,
          zlib,
        }:

        let
          pname = "discord-phoenix";
          version = "2.0.102204";

          src = fetchurl {
            url = "https://stable.dl2.discordapp.net/distro/phoenix/stable/linux/x64/${version}/full.distro";
            hash = "sha256-XAfeyagvi1UQsdkOlftxzgU7LABnoKeyPztHaPYBpGs=";
          };

          gstPlugins = [
            gst_all_1.gstreamer
            gst_all_1.gst-plugins-base
            gst_all_1.gst-plugins-good
            gst_all_1.gst-plugins-bad
            gst_all_1.gst-libav
          ];

          gstPluginPath = lib.makeSearchPathOutput "lib" "lib/gstreamer-1.0" gstPlugins;

          desktopItem = makeDesktopItem {
            name = "discord";
            exec = "discord-phoenix --url -- %u";
            icon = "discord";
            desktopName = "Discord";
            comment = "All-in-one cross-platform voice and text chat (Phoenix native client)";
            genericName = "Instant Messenger";
            categories = [
              "Network"
              "InstantMessaging"
            ];
            mimeTypes = [ "x-scheme-handler/discord" ];
            startupWMClass = "com.discord.libdiscord";
          };

          meta = {
            description = "All-in-one cross-platform voice and text chat (Phoenix native client)";
            homepage = "https://discord.com";
            license = lib.licenses.unfree;
            mainProgram = "discord-phoenix";
            platforms = [ "x86_64-linux" ];
            sourceProvenance = [ lib.sourceTypes.binaryNativeCode ];
          };

          unwrapped = stdenv.mkDerivation {
            pname = "${pname}-unwrapped";
            inherit version src meta;

            nativeBuildInputs = [
              brotli
              makeShellWrapper
            ];

            strictDeps = true;
            dontUnpack = true;
            dontPatchELF = true;
            dontStrip = true;

            installPhase = ''
              runHook preInstall

              mkdir -p "$out/bin" "$out/opt/discord-phoenix" "$out/share"
              brotli -d < "$src" | tar xf - --strip-components=1 -C "$out/opt/discord-phoenix" files
              chmod +x "$out/opt/discord-phoenix/bin/discord-phoenix"

              makeShellWrapper "$out/opt/discord-phoenix/bin/discord-phoenix" "$out/bin/discord-phoenix" \
                --prefix XDG_DATA_DIRS : "${gtk3}/share/gsettings-schemas/${gtk3.name}:${gsettings-desktop-schemas}/share/gsettings-schemas/${gsettings-desktop-schemas.name}:${shared-mime-info}/share" \
                --prefix GST_PLUGIN_SYSTEM_PATH_1_0 : "${gstPluginPath}" \
                --prefix LD_LIBRARY_PATH : "${addDriverRunpath.driverLink}/lib" \
                --suffix VK_ADD_DRIVER_FILES : "${addDriverRunpath.driverLink}/share/vulkan/icd.d"

              ln -s "${desktopItem}/share/applications" "$out/share/"

              runHook postInstall
            '';
          };

          targetPkgs =
            pkgs:
            [
              alsa-lib
              at-spi2-atk
              at-spi2-core
              atk
              cairo
              cups
              curl
              dbus
              expat
              fontconfig
              freetype
              gdk-pixbuf
              glib
              glib-networking
              gsettings-desktop-schemas
              gtk3
              krb5
              libappindicator
              libcxx
              libdbusmenu
              libdrm
              libgbm
              libglvnd
              libnotify
              libpulseaudio
              libuuid
              libva
              libx11
              libxcb
              libxcomposite
              libxcursor
              libxdamage
              libxext
              libxfixes
              libxi
              libxkbcommon
              libxrandr
              libxrender
              libxscrnsaver
              libxshmfence
              libxtst
              mesa
              nspr
              nss
              openssl
              pango
              pciutils
              pipewire
              shared-mime-info
              speechd-minimal
              (lib.getLib pkgs.stdenv.cc.cc)
              systemdLibs
              tzdata
              vulkan-loader
              wayland
              xdg-utils
              xkeyboard-config
              zenity
              zlib
            ]
            ++ gstPlugins;
        in
        buildFHSEnv {
          inherit
            pname
            version
            meta
            targetPkgs
            ;

          executableName = "discord-phoenix";
          runScript = "${unwrapped}/bin/discord-phoenix";

          profile = ''
            # iana-time-zone reads only the first link, not buildFHSEnv's indirection.
            if [[ -L /.host-etc/localtime ]]; then
              ln -sfn "$(readlink /.host-etc/localtime)" /etc/localtime
            fi
            export TZDIR=/usr/share/zoneinfo
            export GIO_EXTRA_MODULES="${dconf.lib}/lib/gio/modules:/usr/lib/gio/modules''${GIO_EXTRA_MODULES:+:$GIO_EXTRA_MODULES}"
          '';

          extraBwrapArgs = [
            "--ro-bind-try /etc/timezone /etc/timezone"
          ];

          extraInstallCommands = ''
            ln -s "${unwrapped}/share" "$out/share"
            ln -s "$out/bin/discord-phoenix" "$out/bin/discord"
            ln -s "$out/bin/discord-phoenix" "$out/bin/Discord" || true
          '';

          passthru = {
            inherit unwrapped;
          };
        }
      ) { };
    })
  ];
}
