param($Enrollment)
try {
    $ErrorActionPreference = 'Stop'
    if (!$Enrollment) { $Enrollment = [Console]::In.ReadToEnd() | ConvertFrom-Json }
    $d = $Enrollment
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
    $curlBytes = [Convert]::FromBase64String($d.curl)
    $hash = [Security.Cryptography.SHA256]::Create()
    try { $digest = [BitConverter]::ToString($hash.ComputeHash($curlBytes)).Replace('-','').ToLowerInvariant() } finally { $hash.Dispose() }
    if ($digest -ne 'b1766b4450ea20037b35a0fdd9e3e004d13c533227a7c5f7cf9c85ff46cecc85') { throw 'Unsupported Windows curl' }
    $curl = Join-Path $private 'curl-8.23.0_11.exe'
    $token = Join-Path $private 'publisher-v2.token'
    $ca = Join-Path $private 'cluster-v2-ca.crt'
    if (![IO.File]::Exists($curl) -or (Get-FileHash -LiteralPath $curl -Algorithm SHA256).Hash -ne $digest) { SaveBytes $curl $curlBytes }
    SaveBytes $token ([Convert]::FromBase64String($d.token))
    SaveBytes $ca ([Convert]::FromBase64String($d.ca))
    $config = @{endpoint=$d.endpoint;token_file=$token;ca_file=$ca;transport='curl-mlkem768';curl_file=$curl;kubernetes_proxy=$true}|ConvertTo-Json
    SaveBytes (Join-Path $cfg 'PartyStats.pq.json') ([Text.Encoding]::UTF8.GetBytes($config))
    SaveBytes (Join-Path $plugins 'PartyStats.py') ([Convert]::FromBase64String($d.plugin))
    Write-Output 'Plugin installed'
} catch {
    [Console]::Error.WriteLine('Installation failed at line ' + $_.InvocationInfo.ScriptLineNumber)
    exit 1
}
