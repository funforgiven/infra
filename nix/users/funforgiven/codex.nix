_: {
  perSystem =
    { pkgs, ... }:
    {
      packages = {
        inherit (pkgs) chatgpt codex;
      };
    };

  dendritic.nixpkgs.allowUnfreePackages = [ "terraform" ];

  home.gui =
    {
      config,
      lib,
      pkgs,
      ...
    }:
    {
      programs.codex.settings = {
        marketplaces.openai-bundled = {
          source_type = "local";
          source = "${config.home.homeDirectory}/.codex/.tmp/bundled-marketplaces/openai-bundled";
        };
        plugins."browser@openai-bundled".enabled = true;
      };

      # Browser verifies that its scripts resolve inside the versioned plugin cache.
      home.activation.installCodexBrowser = lib.hm.dag.entryAfter [ "linkGeneration" ] ''
        run ${lib.getExe pkgs.rsync} --recursive --copy-links --perms --chmod=u+w \
          --checksum --delay-updates --mkpath \
          "${pkgs.chatgpt}/lib/chatgpt/resources/plugins/openai-bundled/plugins/browser/" \
          "$HOME/.codex/plugins/cache/openai-bundled/browser/${pkgs.chatgpt.version}/"
      '';
    };

  home.base.imports = [
    (
      {
        config,
        lib,
        pkgs,
        ...
      }:
      let
        python = pkgs.python312;
        initialConfig = config.home.file.".codex/config.toml".source;
      in
      {
        home.packages = [
          pkgs.awscli2
          pkgs.fd
          pkgs.nodejs
          python
          pkgs.ripgrep
          pkgs.terraform
          pkgs.terraform-mcp-server
          pkgs.uv
        ];

        # Seed the shared Desktop/CLI config once so UI edits survive activation.
        home.file.".codex/config.toml".enable = false;
        home.activation.seedCodexSettings = lib.hm.dag.entryAfter [ "linkGeneration" ] ''
          run ${lib.getExe pkgs.rsync} --ignore-existing --mkpath --perms --chmod=F600 \
            ${initialConfig} "$HOME/.codex/config.toml"
        '';

        programs.codex = {
          enable = true;
          package = pkgs.codex;

          settings = {
            model = "gpt-6.3-astra";
            personality = "pragmatic";

            approval_policy = "on-request";
            approvals_reviewer = "auto_review";
            sandbox_mode = "workspace-write";

            model_reasoning_effort = "xhigh";
            service_tier = "default";
            model_verbosity = "medium";

            mcp_servers.openaiDeveloperDocs = {
              url = "https://developers.openai.com/mcp";
              startup_timeout_sec = 20;
              tool_timeout_sec = 60;
              default_tools_approval_mode = "auto";
            };

            mcp_servers.terraform = {
              command = "${config.home.profileDirectory}/bin/terraform-mcp-server";
              args = [ "stdio" ];
              startup_timeout_sec = 20;
              tool_timeout_sec = 120;
              default_tools_approval_mode = "prompt";
            };
          };
        };
      }

    )
  ];
}
