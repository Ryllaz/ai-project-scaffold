#requires -Version 5.1
[CmdletBinding()]
param(
    [string]$RoleFile,
    [string]$UserName,
    [string]$Revision = 'refs/heads/main'
)

$ErrorActionPreference = 'Stop'
$project = (Get-Location -PSProvider FileSystem).ProviderPath
$installed = Get-Item -LiteralPath (Join-Path $project '.ai-harness') -Force -ErrorAction SilentlyContinue
if ($installed) {
    if (!$installed.PSIsContainer -or ($installed.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw 'The existing .ai-harness path is not a scaffold directory.'
    }
    foreach ($file in 'init.py', 'hooks.py', 'AGENTS.md') {
        if (!(Test-Path -LiteralPath (Join-Path $installed.FullName $file) -PathType Leaf)) {
            throw 'The existing .ai-harness directory is not an installed scaffold.'
        }
    }
}

$python = (Get-Command python -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source
& $python -c 'import sys; sys.exit(sys.version_info < (3, 9))'
if ($LASTEXITCODE -ne 0) { throw 'Install Python 3.9 or newer and add python.exe to PATH.' }

$stage = Join-Path ([IO.Path]::GetTempPath()) ([guid]::NewGuid().ToString())
[void][IO.Directory]::CreateDirectory($stage)
try {
    $archive = Join-Path $stage 'template.zip'
    Invoke-WebRequest -UseBasicParsing "https://codeload.github.com/Ryllaz/ai-project-scaffold/zip/$Revision" -OutFile $archive
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    [IO.Compression.ZipFile]::ExtractToDirectory($archive, $stage)
    $roots = @(Get-ChildItem -LiteralPath $stage -Directory)
    if ($roots.Count -ne 1) { throw 'Unexpected template archive.' }
    $source = Join-Path $roots[0].FullName '.ai-harness'
    if ($installed) {
        & $python -X utf8 -B (Join-Path $source 'connect.py') $project
    } else {
        $setupArgs = @($project)
        if ($RoleFile) { $setupArgs += @('--role-file', $RoleFile) }
        if ($UserName) { $setupArgs += @('--user', $UserName) }
        & $python -X utf8 -B (Join-Path $source 'init.py') @setupArgs
    }
    if ($LASTEXITCODE -ne 0) { throw "Harness setup failed (exit $LASTEXITCODE)." }
} finally {
    Remove-Item -LiteralPath $stage -Recurse -Force
}
