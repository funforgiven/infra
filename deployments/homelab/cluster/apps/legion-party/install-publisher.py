"""Install the generic PartyStats plugin on a phBot Windows host via pinned SSH."""

import argparse
import base64
import json
import subprocess
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ssh-config", required=True)
    parser.add_argument("--host", required=True)
    parser.add_argument("--phbot-dir", required=True)
    args = parser.parse_args()
    api = subprocess.check_output(
        [
            "kubectl",
            "config",
            "view",
            "--minify",
            "-o",
            "jsonpath={.clusters[0].cluster.server}",
        ],
        text=True,
    ).strip()
    if not api.startswith("https://"):
        parser.error("The Kubernetes context must use HTTPS")
    endpoint = (
        api.rstrip("/")
        + "/api/v1/namespaces/games/services/legion-ingest:http/proxy/v1/report"
    )
    secret = json.loads(
        subprocess.check_output(
            [
                "kubectl",
                "-n",
                "games",
                "get",
                "secret",
                "legion-publisher-token",
                "-o",
                "json",
            ]
        )
    )["data"]
    plugin = Path(__file__).with_name("PartyStats.py").read_bytes()
    payload = {
        "plugin": base64.b64encode(plugin).decode(),
        "endpoint": endpoint,
        "root": args.phbot_dir,
        "token": secret["token"],
        "ca": secret["ca.crt"],
    }
    encoded = base64.b64encode(json.dumps(payload).encode()).decode()
    command = r"""
$ErrorActionPreference = 'Stop'
$d = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('PAYLOAD')) | ConvertFrom-Json
$cfg = Join-Path $d.root 'Config'
$plugins = Join-Path $d.root 'Plugins'
if (!(Test-Path -LiteralPath $cfg) -or !(Test-Path -LiteralPath $plugins)) { throw 'Invalid phBot directory' }
$private = Join-Path $env:LOCALAPPDATA 'phBotPartyStats'
[void][IO.Directory]::CreateDirectory($private)
$acl = [Security.AccessControl.DirectorySecurity]::new()
$acl.SetAccessRuleProtection($true,$false)
foreach ($sid in @([Security.Principal.WindowsIdentity]::GetCurrent().User,[Security.Principal.SecurityIdentifier]::new('S-1-5-18'))) {
    $acl.AddAccessRule([Security.AccessControl.FileSystemAccessRule]::new($sid,'FullControl','ContainerInherit,ObjectInherit','None','Allow'))
}
Set-Acl -LiteralPath $private -AclObject $acl
function SaveBytes($path,$bytes) {
    $tmp = $path + '.' + [Guid]::NewGuid().ToString('N') + '.tmp'
    $backup = $tmp + '.previous'
    try {
        [IO.File]::WriteAllBytes($tmp,$bytes)
        if ([IO.File]::Exists($path)) { [IO.File]::Replace($tmp,$path,$backup) } else { [IO.File]::Move($tmp,$path) }
    } finally {
        [IO.File]::Delete($tmp)
        [IO.File]::Delete($backup)
    }
}
$token = Join-Path $private 'publisher.token'
$ca = Join-Path $private 'cluster-ca.crt'
SaveBytes $token ([Convert]::FromBase64String($d.token))
SaveBytes $ca ([Convert]::FromBase64String($d.ca))
$config = @{endpoint=$d.endpoint;token_file=$token;ca_file=$ca;kubernetes_proxy=$true}|ConvertTo-Json
SaveBytes (Join-Path $cfg 'PartyStats.json') ([Text.Encoding]::UTF8.GetBytes($config))
SaveBytes (Join-Path $plugins 'PartyStats.py') ([Convert]::FromBase64String($d.plugin))
'Plugin installed'
""".replace("PAYLOAD", encoded)
    script = (
        "& {\ntry {\n"
        + command
        + "\n} catch { [Console]::Error.WriteLine('Installation failed at line ' + $_.InvocationInfo.ScriptLineNumber); exit 1 }\n}\n\n"
    )
    result = subprocess.run(
        [
            "ssh",
            "-T",
            "-F",
            args.ssh_config,
            "-o", "StrictHostKeyChecking=yes",
            "-o", "ControlPath=none",
            "-o", "KexAlgorithms=mlkem768x25519-sha256,sntrup761x25519-sha512,sntrup761x25519-sha512@openssh.com",
            "-o", "Ciphers=chacha20-poly1305@openssh.com,aes256-gcm@openssh.com",
            args.host,
            "powershell.exe",
            "-NoProfile",
            "-NonInteractive",
            "-Command",
            "-",
        ],
        input=script,
        text=True,
        capture_output=True,
        timeout=50,
        check=False,
    )
    if result.returncode or "Plugin installed" not in result.stdout:
        raise SystemExit(
            "Plugin installation failed; diagnostics suppressed to protect enrollment"
        )
    print("Plugin and private telemetry settings installed")


if __name__ == "__main__":
    main()
