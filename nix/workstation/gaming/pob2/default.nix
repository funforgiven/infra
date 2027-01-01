_: {
  home.base =
    {
      config,
      lib,
      pkgs,
      ...
    }:
    let
      json = pkgs.formats.json { };
      initialConfig = json.generate "pob2-config.json" {
        lang = "en";
      };
      skillDir = "${pkgs.pob2}/share/pob2/skill";
    in
    {
      home.packages = [ pkgs.pob2 ];

      home.file = {
        ".claude/skills/pob2".source = skillDir;
        ".codex/skills/pob2".source = skillDir;
        ".gemini/config/skills/pob2".source = skillDir;
      };

      # Seed English as the initial CLI language once while letting `pob2 lang` persist overrides.
      home.activation.seedPob2Config = lib.hm.dag.entryAfter [ "linkGeneration" ] ''
        run ${lib.getExe pkgs.rsync} --ignore-existing --mkpath --perms --chmod=F600 \
          ${initialConfig} ${lib.escapeShellArg "${config.xdg.dataHome}/pob4agents2/config.json"}
      '';
    };
}
