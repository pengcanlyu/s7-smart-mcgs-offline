#Requires -Version 7.2
[CmdletBinding()]
param(
    [ValidateSet('Both','PLC','HMI')][string]$Component='Both',
    [string]$Root=(Join-Path $HOME '.local/share/s7-offline'),
    [string]$Cache,
    [string]$Python,
    [string]$Editor='C:\Program Files (x86)\Siemens\STEP 7-MicroWIN SMART\MWSmart.exe'
)
$ErrorActionPreference='Stop'
Set-StrictMode -Version Latest
if (!$IsWindows) {throw 'Windows is required'}
$Root=[IO.Path]::GetFullPath($Root)
if ($Root -notmatch '^[A-Za-z]:\\' -or (Test-Path -LiteralPath $Root)) {throw 'Choose a NEW local installation folder'}
if ($Root.StartsWith("$PSScriptRoot\",[StringComparison]::OrdinalIgnoreCase)) {throw 'Keep runtime outside the repository'}
if ($Root.Contains("'") -or $Editor.Contains("'")) { throw 'Avoid apostrophes in TOML paths' }
if ($Component -ne 'HMI' -and (!(Test-Path -LiteralPath $Editor -PathType Leaf) -or [IO.Path]::GetFileName($Editor) -ine 'MWSmart.exe')) {throw 'Pass -Editor with the path to the approved Micro/WIN SMART V2.8 executable or use -Component HMI'}
$incoming=Join-Path $Root 'downloads'
[void][IO.Directory]::CreateDirectory($incoming)
function Fetch-Verified([string]$Name,[string]$Url,[string]$Hash) {
    $to=Join-Path $incoming $Name
    if ($Cache) {
        Copy-Item -LiteralPath (Join-Path $Cache $Name) -Destination $to
    } else {
        & curl.exe --fail --silent --show-error --location --proto '=https' --proto-redir '=https' --max-time 200 --retry 2 --output $to $Url
        if ($LASTEXITCODE) {throw "Cannot download $Name"}
    }
    if ((Get-FileHash -LiteralPath $to -Algorithm SHA256).Hash -ne $Hash) { throw "Hash mismatch: $Name" }
    return $to
}
$packages=@()
if ($Component -ne 'HMI') {
    $wheel='smart200_mcp-0.6.0-py3-none-any.whl'
    $packages+=Fetch-Verified $wheel "https://raw.githubusercontent.com/xzcnmb/Smart200MCP/0e32cc40dc27d607b138e0f1e2f7ecb0356dee2d/dist/$wheel" 'cc73a026b0719a0a1d5ac3a6394887645a2063b8724931fb552009b6523947c3'
    $packages+=@('mcp==2.3.0','pywinauto==0.6.9','python-snap7==3.8.0','pywin32==312','comtypes==1.5.0')
}
if ($Component -ne 'PLC') {
    $commit='806fddb1e9ef5beadc329bd83f613ef8d0301ea1'
    $zip=Fetch-Verified 'mcgs-base.zip' "https://codeload.github.com/SuperWater925/mcgs-engineering-skill/zip/$commit" 'd70a7273821f98a228b587ed5cf56d2b7be65927498696d1e4c396ebbde7c417'
    $packages+='Pillow==12.3.0'
}
$venv=Join-Path $Root '.venv'
$py=Join-Path $venv 'Scripts/python.exe'
if ($Python) {
    & $Python -I -c "import sys;assert sys.version_info[:2]==(3,12) and sys.maxsize>2**32"
    if ($LASTEXITCODE) {throw 'Expected Python 3.12 x64'}
    & $Python -I -m venv $venv
    if ($LASTEXITCODE) {throw 'venv failed'}
    & $py -I -m pip install --disable-pip-version-check @packages
} else {
    Get-Command uv -ErrorAction Stop | Out-Null
    & uv venv --python 3.12 $venv
    if ($LASTEXITCODE) {throw 'uv venv failed'}
    & uv pip install --python $py @packages
}
if ($LASTEXITCODE) {throw 'Dependency installation failed'}
& $py -I -c "import sys;assert sys.version_info[:2]==(3,12) and sys.maxsize>2**32"
if ($LASTEXITCODE) {throw 'Check Python architecture'}
if ($Component -ne 'HMI') {
    $svc=Join-Path $Root 'plc'
    [void][IO.Directory]::CreateDirectory($svc)
    $app=Join-Path $svc 'offline.py'
    Copy-Item -LiteralPath "$PSScriptRoot/offline.py" -Destination $app
    $editorPath=(Resolve-Path -LiteralPath $Editor).Path
    @"
[mcp_servers.smart200-mcp]
command = '$py'
args = ["-I", "-B", "-X", "utf8", '$app']
cwd = '$svc'
startup_timeout_sec = 60
tool_timeout_sec = 300
enabled_tools = [
  "smart_doctor", "smart_copy_project", "smart_probe", "smart_analyze",
  "smart_symbols", "smart_function_blocks", "smart_compare", "smart_awl_analyze",
  "smart_overview", "smart_xref", "smart_compile_and_export", "smart_validate_project",
  "smart_edit_copy",
]
[mcp_servers.smart200-mcp.env]
SMART200_EXE = '$editorPath'
"@ | Set-Content -LiteralPath "$Root/smart200-mcp.toml" -Encoding utf8NoBOM
    & $py -I -B -X utf8 -c "import runpy,sys,tomllib;cfg=tomllib.load(open(sys.argv[1],'rb'))['mcp_servers']['smart200-mcp'];ns=runpy.run_path(cfg['args'][-1]);assert len(cfg['enabled_tools'])==13" "$Root/smart200-mcp.toml"
    if ($LASTEXITCODE) {throw 'Offline entry point could not load'}
}
if ($Component -ne 'PLC') {
    [IO.Compression.ZipFile]::ExtractToDirectory($zip,$incoming)
    $hmi=Join-Path $Root 'hmi'
    [IO.Directory]::Move((Join-Path $incoming "mcgs-engineering-skill-$commit"),$hmi)
    # Keep upstream as a dependency, not an auto-discovered skill or project instructions.
    foreach ($doc in @('SKILL.md','AGENTS.md')) {
        if (Test-Path -LiteralPath "$hmi/$doc") {Rename-Item -LiteralPath "$hmi/$doc" -NewName "upstream-$doc.txt"}
    }
    Copy-Item -LiteralPath "$PSScriptRoot/webui_export.py" -Destination "$hmi/scripts/webui_export.py"
    & $py -I -B -X utf8 "$hmi/scripts/webui_export.py" --help | Out-Null
    if ($LASTEXITCODE) {throw 'WebUI script could not load'}
}
Write-Output "Runtime: $Root"
Write-Output 'No project opened. Register the TOML fragment and the skill separately as needed.'
