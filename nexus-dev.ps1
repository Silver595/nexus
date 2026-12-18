param(
    [ValidatePattern('^nexus-dev(?:-[a-z0-9]+)*$')][string]$Project = 'nexus-dev-win',
    [ValidateRange(1024, 65535)][int]$Port = 8081,
    [switch]$CheckConfig,
    [switch]$SkipAdmin
)

$ErrorActionPreference = 'Stop'
$state = Join-Path $PSScriptRoot '.nexus-dev'
if ($Project -ne 'nexus-dev') { $state = Join-Path $state $Project }
$envFile = Join-Path $state 'dev.env'
$tls = Join-Path $state 'tls'
$composeFile = Join-Path $PSScriptRoot 'compose.yaml'
$savedEnvironment = @{}

function Invoke-Docker {
    & docker @args
    if ($LASTEXITCODE -ne 0) { throw "Docker exited with code $LASTEXITCODE." }
}

function New-LocalPassword {
    $bytes = New-Object byte[] 32
    $random = [Security.Cryptography.RandomNumberGenerator]::Create()
    try { $random.GetBytes($bytes) } finally { $random.Dispose() }
    return [BitConverter]::ToString($bytes).Replace('-', '').ToLowerInvariant()
}

function Get-VaultSealStatus {
    $output = & docker @compose exec -T vault bao status -format=json
    if ($LASTEXITCODE -notin @(0, 2)) { throw 'Could not read the development vault status.' }
    $output | ConvertFrom-Json
}

try {
    Get-ChildItem Env: | Where-Object Name -Match '^(NEXUS_|COMPOSE_)' | ForEach-Object {
        $savedEnvironment[$_.Name] = $_.Value
        [Environment]::SetEnvironmentVariable($_.Name, $null, 'Process')
    }
    $engine = & docker info --format '{{.OSType}}' 2>$null
    if ($LASTEXITCODE -ne 0 -and -not $CheckConfig) {
        Invoke-Docker desktop start --timeout 120
        $engine = Invoke-Docker info --format '{{.OSType}}'
    }
    if ($engine -ne 'linux') { throw 'Start Docker Desktop with its Linux engine.' }
    if (-not (Test-Path -LiteralPath $state)) {
        $null = New-Item -ItemType Directory -Path $state
        $acl = Get-Acl -LiteralPath $state
        $acl.SetAccessRuleProtection($true, $false)
        $owner = [Security.Principal.WindowsIdentity]::GetCurrent().User
        $rule = New-Object Security.AccessControl.FileSystemAccessRule($owner, 'FullControl', 'ContainerInherit,ObjectInherit', 'None', 'Allow')
        $acl.SetAccessRule($rule)
        Set-Acl -LiteralPath $state -AclObject $acl
    }
    if (-not (Test-Path -LiteralPath $envFile -PathType Leaf)) {
        $volumes = Invoke-Docker volume ls --quiet --filter "label=com.docker.compose.project=$project"
        if ($volumes) { throw 'The existing nexus-dev volumes require their original dev.env.' }
        $config = @("NEXUS_VAULT_MODE=synthetic")
        foreach ($role in 'BOOTSTRAP', 'MIGRATOR', 'RUNTIME') {
            $config += "NEXUS_DB_${role}_PASSWORD=$(New-LocalPassword)"
        }
        $file = [IO.File]::Open($envFile, 'CreateNew')
        try {
            $writer = New-Object IO.StreamWriter($file)
            try { $writer.WriteLine(($config -join "`n")) } finally { $writer.Dispose() }
        } finally { $file.Dispose() }
    }
    if (-not (Test-Path -LiteralPath $tls)) {
        $openssl = Get-Command openssl.exe -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source
        if (-not $openssl) { $openssl = Join-Path $env:ProgramFiles 'Git/usr/bin/openssl.exe' }
        if (-not (Test-Path -LiteralPath $openssl -PathType Leaf)) { throw 'OpenSSL is required for first-run TLS setup. Git for Windows includes it.' }
        $pendingTls = Join-Path $state ([Guid]::NewGuid().ToString())
        $null = New-Item -ItemType Directory -Path $pendingTls
        $process = Start-Process -FilePath $openssl -ArgumentList ('req -x509 -newkey rsa:3072 -nodes -days 825 -subj /CN=vault ' +
            '-addext subjectAltName=DNS:vault,IP:127.0.0.1 -keyout key.pem -out cert.pem') `
            -WorkingDirectory $pendingTls -WindowStyle Hidden -Wait -PassThru
        if ($process.ExitCode -ne 0) { throw 'Could not generate the development TLS certificate.' }
        Move-Item -LiteralPath $pendingTls -Destination $tls
    }
    foreach ($fileName in 'cert.pem', 'key.pem') {
        $filePath = Join-Path $tls $fileName
        if (-not (Test-Path -LiteralPath $filePath -PathType Leaf) -or (Get-Item -LiteralPath $filePath).Length -eq 0) {
            throw 'The development TLS directory is incomplete. Restore its certificate and key.'
        }
    }
    $env:NEXUS_VAULT_TLS_DIR = $tls.Replace('\', '/')
    $env:NEXUS_VAULT_MODE = 'synthetic'
    $env:NEXUS_PORT = "$Port"
    $compose = @('compose', '--env-file', $envFile, '-p', $project, '-f', $composeFile)
    if ($CheckConfig) {
        $resolved = Invoke-Docker @compose config --format json | ConvertFrom-Json
        $resolved.volumes.PSObject.Properties | ForEach-Object { $_.Value.name }
        $resolved.services.PSObject.Properties | ForEach-Object {
            $_.Value.volumes | Select-Object type, source, target, read_only | Format-Table
        }
        $resolved.services.app.ports | Select-Object host_ip, published, target
        return
    }
    Invoke-Docker @compose up --build -d --wait db migrate app vault
    if (-not $SkipAdmin) {
        Invoke-Docker @compose run --rm --no-deps migrate python -m app.admin ensure
        $vault = Get-VaultSealStatus
        if (-not $vault.initialized) {
            Write-Host 'Save the new development vault recovery shares and operator token securely before continuing.'
            Invoke-Docker @compose exec vault bao operator init
            $vault = Get-VaultSealStatus
        }
        if ($vault.sealed) {
            Write-Host 'Enter the development vault unseal shares at the prompts.'
            for ($share = 0; $vault.sealed -and $share -lt $vault.t; $share++) {
                Invoke-Docker @compose exec vault bao operator unseal
                $vault = Get-VaultSealStatus
            }
            if ($vault.sealed) { throw 'The vault is still sealed. Run the launcher again with the required distinct shares.' }
        }
        $probe = 'from app.config import load_settings; from app.credentials.vault import Vault; print(Vault(load_settings()).status())'
        $status = Invoke-Docker @compose exec -T app python -c $probe
        if ($status -eq 'unconfigured') {
            Invoke-Docker @compose exec app python -m app.credentials.provision
            $status = Invoke-Docker @compose exec -T app python -c $probe
        }
        if ($status -ne 'available') {
            throw "The app is running at http://127.0.0.1:$Port, but the vault is $status. Check the development vault and its AppRole identity."
        }
    }
    Write-Host "Open http://127.0.0.1:$Port"
} finally {
    foreach ($name in 'NEXUS_VAULT_TLS_DIR', 'NEXUS_VAULT_MODE', 'NEXUS_PORT') {
        [Environment]::SetEnvironmentVariable($name, $null, 'Process')
    }
    foreach ($name in $savedEnvironment.Keys) {
        [Environment]::SetEnvironmentVariable($name, $savedEnvironment[$name], 'Process')
    }
}
