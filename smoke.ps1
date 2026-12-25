#Requires -Version 7.2
[CmdletBinding()]
param(
    [string]$Root=(Join-Path $HOME '.local/share/s7-offline'),
    [string]$PLC, [string]$Hmi, [string]$Out,
    [switch]$TestHmiEdit
)
$ErrorActionPreference='Stop'
Set-StrictMode -Version Latest
if (!$PLC -and !$Hmi) {throw 'Specify -PLC and/or -Hmi'}
if ($TestHmiEdit -and !$Hmi) {throw '-TestHmiEdit requires -Hmi'}
$rootPath=(Get-Item -LiteralPath $Root).FullName
$py=Join-Path $rootPath '.venv/Scripts/python.exe'
if ($PLC) {
    & $py -I -B -X utf8 "$PSScriptRoot/check.py" --root $rootPath --project $PLC
    if ($LASTEXITCODE){throw 'PLC copy or static inspection failed'}
}
if (!$Hmi){return}
if (!$Out -or (Test-Path -LiteralPath $Out)) {throw 'Specify -Out with a NEW folder outside the repository'}
$source=(Get-Item -LiteralPath $Hmi).FullName
if ([IO.Path]::GetExtension($source) -ine '.MCP'){throw 'Expected saved McgsPro .MCP'}
$Out=[IO.Path]::GetFullPath($Out)
if ($Out.StartsWith("$PSScriptRoot\",[StringComparison]::OrdinalIgnoreCase) -or $Out.StartsWith("$rootPath\",[StringComparison]::OrdinalIgnoreCase)){throw 'Separate evidence from toolkit and runtime'}
$h=Join-Path $rootPath 'hmi'
$entry=Join-Path $h 'run.ps1'
function Export-Ui($src,$folder){
    & $py -I -B -X utf8 "$h/scripts/webui_export.py" --project $src --out $folder | Out-Host
    if ($LASTEXITCODE){throw 'WebUI export failed'}
    $m=Get-Content -Raw -LiteralPath "$folder/manifest.json" -Encoding utf8 | ConvertFrom-Json
    if ($m.source_sha256 -ne (Get-FileHash -LiteralPath $src).Hash){throw 'Stale evidence'}
    return $m
}
$env:MCGS_PYTHON=$py
$initial=(Get-FileHash -LiteralPath $source).Hash
try {
    $before=Export-Ui $source "$Out/before"
    Write-Output ("Pages: {0}; channels: {1}" -f $before.pages.Count,$before.channel_count)
    if ($TestHmiEdit){
        $name='OfflineSmoke_'+[guid]::NewGuid().ToString('N').Substring(0,8)
        $demo=Join-Path $Out 'TEST_ONLY.MCP'
        $inputPath=Join-Path $Out 'source.MCP'
        Copy-Item -LiteralPath $source -Destination $inputPath
        @{source_sha256=$initial.ToLowerInvariant();add_variables=@(@{name=$name;type='boolean';initial='0'})} |
            ConvertTo-Json -Depth 6 | Set-Content -LiteralPath "$Out/test.json" -Encoding utf8NoBOM
        & pwsh -NoProfile -File $entry edit --source $inputPath --spec "$Out/test.json" --output $demo
        if ($LASTEXITCODE) {throw 'Edit transaction failed'}
        $after=Export-Ui $demo "$Out/after"
        $vars=Get-Content -LiteralPath "$Out/after/variables.json" -Raw -Encoding utf8 | ConvertFrom-Json -AsHashtable
        if (!$vars.Contains($name) -or $vars[$name].channel_indexes.Count -ne 0 -or $after.variable_count -ne ($before.variable_count+1)) {throw 'Unexpected variable result'}
        foreach ($rel in @('channels.json','strategies.json','controls.csv','bindings.csv')+@($before.pages.file)){
            if ((Get-FileHash -LiteralPath "$Out/before/$rel").Hash -ne (Get-FileHash -LiteralPath "$Out/after/$rel").Hash) {throw "Unexpected change: $rel"}
        }
        Write-Output "Isolated smoke test only: $name. No production use."
    }
} finally {
    if ((Get-FileHash -LiteralPath $source).Hash -ne $initial){throw 'Original has changed; stop and review'}
}
