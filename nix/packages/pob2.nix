{ lib, ... }:
{
  perSystem =
    { pkgs, ... }:
    {
      packages = lib.optionalAttrs (lib.meta.availableOn pkgs.stdenv.hostPlatform pkgs.pob2) {
        inherit (pkgs) pob2;
      };
    };

  dendritic.nixpkgs.overlays = [
    (final: _prev: {
      pob2 = final.callPackage (
        {
          lib,
          stdenv,
          stdenvNoCC,
          fetchFromGitHub,
          fetchurl,
          fetchPnpmDeps,
          pnpm,
          pnpmConfigHook,
          nodejs-slim_26,
          typescript,
          patchelf,
          makeShellWrapper,
          unzip,
          wl-clipboard,
          zlib,
        }:
        let
          pname = "pob2";
          version = "0.2.24";
          luajitCommit = "2460b3ff93a1c955de3d62cfc825de7d68dc272e";
          luautf8Tag = "0.1.6";

          src = fetchFromGitHub {
            owner = "Path-of-Agents";
            repo = "pob4agents";
            tag = "poe2-v${version}";
            hash = "sha256-qJzU7IJDJ20fakhGmHxMLCx9+clnZgYZJcYsAjIo554=";
          };

          luajitSrc = fetchFromGitHub {
            owner = "LuaJIT";
            repo = "LuaJIT";
            rev = luajitCommit;
            hash = "sha256-6IY88Bo2EbVXo3x2d4COsqf+OzQox9QVX0BtPR9olek=";
          };

          luautf8Src = fetchFromGitHub {
            owner = "starwing";
            repo = "luautf8";
            tag = luautf8Tag;
            hash = "sha256-FbA28PhICo6LJPiGxvkVkYnDjFr74Zr3lJcOAC8rA+Y=";
          };

          # Verified against poe2-v0.2.24 SHA256SUMS.txt + Ed25519 SHA256SUMS.txt.sig.
          engineZip = fetchurl {
            url = "https://github.com/Path-of-Agents/pob4agents/releases/download/poe2-v${version}/pob2-engine.zip";
            hash = "sha256-C4mcTD88ag116c7aZ+q7yJqdUuC9Pn+GA5BjcReGrxc=";
          };

          zhPackZip = fetchurl {
            url = "https://github.com/Path-of-Agents/pob4agents/releases/download/poe2-v${version}/pob2-zh-pack.zip";
            hash = "sha256-0BgsmXv5nYJLDERgAgmqtFl/lBbD0ulOB6wJAovlU00=";
          };

          # PoB2 requires LuaJIT commit 2460b3f for compound assignment (+= / ..=) syntax
          # and starwing/luautf8 0.1.6 for Unicode handling, plus RPATH to zlib for FFI.
          posixRuntime = stdenv.mkDerivation {
            pname = "pob2-luajit-runtime";
            version = "${builtins.substring 0 7 luajitCommit}-${luautf8Tag}";

            dontUnpack = true;
            dontConfigure = true;

            nativeBuildInputs = [ patchelf ];
            buildInputs = [ zlib ];

            buildPhase = ''
              runHook preBuild

              cp -r ${luajitSrc} luajit-src
              chmod -R u+w luajit-src
              make -C luajit-src/src -j"$NIX_BUILD_CORES" \
                BUILDMODE=static \
                CC="$CC" \
                HOST_CC="$CC" \
                amalg

              "$CC" -O2 -fPIC -shared \
                -Iluajit-src/src \
                ${luautf8Src}/lutf8lib.c \
                -o lua-utf8.so

              runHook postBuild
            '';

            installPhase = ''
              runHook preInstall

              install -Dm755 luajit-src/src/luajit "$out/bin/luajit"
              install -Dm755 lua-utf8.so "$out/bin/lua-utf8.so"
              printf 'luajit=%s lua-utf8=%s\n' "${luajitCommit}" "${luautf8Tag}" > "$out/bin/runtime.stamp"

              runHook postInstall
            '';

            postFixup = ''
              patchelf --add-rpath "${lib.makeLibraryPath [ zlib ]}" "$out/bin/luajit"
            '';

            doInstallCheck = true;
            installCheckPhase = ''
              runHook preInstallCheck

              LUA_CPATH="$out/bin/?.so;;" "$out/bin/luajit" -e '
                local count = 1
                count += 41
                assert(count == 42, "compound += failed")
                local s = "poe"
                s ..= "2"
                assert(s == "poe2", "compound ..= failed")
                local utf8 = require("lua-utf8")
                assert(utf8.len("精魂") == 2, "lua-utf8 failed")
                local ffi = require("ffi")
                local z = ffi.load("libz.so.1")
                ffi.cdef("const char *zlibVersion(void);")
                assert(ffi.string(z.zlibVersion()) ~= "", "zlib version failed")
              '

              runHook postInstallCheck
            '';
          };

          engineBundle = stdenvNoCC.mkDerivation {
            pname = "pob2-engine-bundle";
            inherit version;

            dontUnpack = true;
            dontConfigure = true;
            dontBuild = true;

            nativeBuildInputs = [ unzip ];

            installPhase = ''
              runHook preInstall

              mkdir -p "$out"
              unzip -q ${engineZip} -d "$out"
              unzip -q ${zhPackZip} -d "$out"
              ln -s ${posixRuntime}/bin "$out/bin"

              runHook postInstall
            '';

            doInstallCheck = true;
            installCheckPhase = ''
              runHook preInstallCheck

              test -f "$out/PoE2/Launch.lua"
              test -f "$out/PoE2/TreeData/1_0/tree.lua"
              test -f "$out/Data/bridge/bridge.lua"
              test -x "$out/bin/luajit"
              test -f "$out/bin/lua-utf8.so"
              test -f "$out/bin/runtime.stamp"

              runHook postInstallCheck
            '';
          };

          pnpm26 = pnpm.override { nodejs-slim = nodejs-slim_26; };

          workspacePackages = [
            "analyzer"
            "build-import"
            "core"
            "craft"
            "game-data"
            "game-store"
            "lua-bridge"
            "market"
            "platform"
            "schema"
            "solvers"
            "updater"
          ];
        in
        stdenvNoCC.mkDerivation (finalAttrs: {
          inherit pname version src;

          sourceRoot = "${finalAttrs.src.name}/poe2";

          pnpmWorkspaces = [ "@pob4agents/pob2-cli..." ];

          pnpmDeps = fetchPnpmDeps {
            inherit (finalAttrs)
              pname
              version
              src
              sourceRoot
              pnpmWorkspaces
              ;
            pnpm = pnpm26;
            fetcherVersion = 5;
            hash = "sha256-+vn+kq/o7MTpYks7iz5Yzbh30IVGFRaCQtxnJQJPwsw=";
          };

          nativeBuildInputs = [
            makeShellWrapper
            nodejs-slim_26
            pnpm26
            pnpmConfigHook
            typescript
          ];

          buildInputs = [ nodejs-slim_26 ];

          buildPhase = ''
            runHook preBuild

            tsc -b apps/cli

            runHook postBuild
          '';

          installPhase = ''
            runHook preInstall

            rm -rf node_modules apps/cli/node_modules packages/*/node_modules
            pnpm install \
              --offline \
              --prod \
              --ignore-scripts \
              --frozen-lockfile \
              --filter "@pob4agents/pob2-cli..."

            libDir="$out/lib/pob2"
            mkdir -p "$libDir/apps/cli/dist" "$libDir/packages" "$out/bin" "$out/share/pob2"

            cp -a package.json CHANGELOG.md LICENSE ATTRIBUTION.md "$libDir/"
            cp -a assets skill node_modules "$libDir/"

            cp -a apps/cli/package.json "$libDir/apps/cli/"
            cp -a apps/cli/dist/src "$libDir/apps/cli/dist/"
            if [ -d apps/cli/node_modules ]; then
              cp -a apps/cli/node_modules "$libDir/apps/cli/"
            fi

            for pkg in ${lib.escapeShellArgs workspacePackages}; do
              mkdir -p "$libDir/packages/$pkg/dist"
              cp -a "packages/$pkg/package.json" "$libDir/packages/$pkg/"
              cp -a "packages/$pkg/dist/src" "$libDir/packages/$pkg/dist/"
              if [ -d "packages/$pkg/node_modules" ]; then
                cp -a "packages/$pkg/node_modules" "$libDir/packages/$pkg/"
              fi
            done

            ln -s ${engineBundle} "$out/share/pob2/engine"
            ln -s ${posixRuntime} "$out/share/pob2/runtime"
            ln -s "$libDir/skill" "$out/share/pob2/skill"

            makeShellWrapper "${lib.getExe nodejs-slim_26}" "$out/bin/pob2" \
              --add-flags "$libDir/apps/cli/dist/src/cli/index.js" \
              --set-default POB2_ENGINE_DIR "$out/share/pob2/engine" \
              --set-default POB2_ASSETS_DIR "$libDir/assets" \
              --set-default POB2_LUAJIT "$out/share/pob2/runtime/bin/luajit" \
              --set-default POB2_NO_SKILL_SYNC "1" \
              --suffix PATH : "${lib.makeBinPath [ wl-clipboard ]}"

            runHook postInstall
          '';

          doInstallCheck = true;
          installCheckPhase = ''
            runHook preInstallCheck

            rt="$(mktemp -d)"
            trap 'POB2_RUNTIME_DIR="$rt/runtime" POB2_OFFLINE=1 "$out/bin/pob2" stop --json >/dev/null 2>&1 || true; rm -rf "$rt"' EXIT

            export HOME="$rt/home"
            mkdir -p "$HOME" "$rt/runtime"
            export POB2_RUNTIME_DIR="$rt/runtime"
            export POB2_OFFLINE=1

            assert_json() {
              local label="$1"
              local expr="$2"
              shift 2
              local payload
              payload="$("$out/bin/pob2" "$@")"
              "${lib.getExe nodejs-slim_26}" -e '
                const data = JSON.parse(process.argv[1]);
                const ok = Function("d", "return (" + process.argv[2] + ");")(data);
                if (!ok) {
                  console.error("Assertion failed for " + process.argv[3] + ":", JSON.stringify(data));
                  process.exit(1);
                }
              ' "$payload" "$expr" "$label"
            }

            assert_json "version" 'd.ok === true && d.version === "${version}"' --version --json
            assert_json "about" 'd.ok === true' about --json
            assert_json "assets" 'd.ok === true && d.ssotAssetsReady === true' assets --json
            assert_json "ground" 'd.ok === true' ground "Spirit" --json
            assert_json "waystone-regex" 'd.ok === true' regex waystone --list --json

            # Boot the real headless PoB2 LuaJIT daemon against the read-only Nix store engine.
            assert_json "status" 'd.ok === true && d.alive === true && d.engineAvailable === true && d.main?.alive === true' status --json
            assert_json "ground-verify" 'd.ok === true' ground --verify --json
            assert_json "stop" 'd.ok === true' stop --json

            runHook postInstallCheck
          '';

          passthru = {
            inherit engineBundle posixRuntime;
          };

          meta = {
            description = "Headless Path of Building 2 CLI for Path of Exile 2";
            homepage = "https://github.com/Path-of-Agents/pob4agents";
            license = lib.licenses.gpl3Only;
            mainProgram = "pob2";
            platforms = lib.platforms.linux;
          };
        })
      ) { };
    })
  ];
}
