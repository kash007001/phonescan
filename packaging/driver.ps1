# 装苹果 USB 驱动：从苹果官网下载 iTunes 安装包，核对苹果签名，只装其中的驱动，不装 iTunes。需要管理员权限。
param([switch]$Show, [string]$Lang)
$ErrorActionPreference = 'Stop'
$env:PSModulePath = "$PSHOME\Modules"  # 装过新版 PowerShell 的电脑会混进不兼容的模块
$zh = if ($Lang) { $Lang -eq 'zh' } else { (Get-UICulture).Name -like 'zh*' }
function Say($cn, $en) { if ($zh) { Write-Host $cn } else { Write-Host $en } }
function Ready { $s = Get-Service 'Apple Mobile Device Service' -ErrorAction SilentlyContinue; if ($s -and $s.Status -ne 'Running') { try { Start-Service $s.Name } catch {} }; [bool]$s }
$dir = Join-Path $env:TEMP ('PhoneScan-' + [guid]::NewGuid())
$code = 1
try {
  $listening = Get-NetTCPConnection -LocalPort 27015 -State Listen -ErrorAction SilentlyContinue
  if ($listening -or (Ready)) { Say '苹果驱动已经有了。' 'The Apple driver is already installed.'; $code = 0; return }
  New-Item -ItemType Directory $dir | Out-Null
  $exe = Join-Path $dir 'iTunes64Setup.exe'
  Say '正在从苹果官网下载驱动（约 200 MB），请稍等…' 'Downloading the driver from Apple (about 200 MB). Please wait...'
  & "$env:SystemRoot\System32\curl.exe" -L --fail --silent --show-error --retry 3 --connect-timeout 20 -o $exe 'https://www.apple.com/itunes/download/win64'
  if ($LASTEXITCODE) { throw "download $LASTEXITCODE" }
  $sig = Get-AuthenticodeSignature $exe
  if ($sig.Status -ne 'Valid' -or $sig.SignerCertificate.Subject -notmatch 'O="?Apple Inc\.') { throw 'signature' }
  Say '下载完成，正在安装…' 'Download complete. Installing...'
  Start-Process $exe -ArgumentList '/extract', "`"$dir`"" -Wait
  $msi = Get-ChildItem $dir -Recurse -Filter 'AppleMobileDeviceSupport*.msi' | Select-Object -First 1
  if (-not $msi) { throw ('extract: ' + ((Get-ChildItem $dir -Recurse).Name -join ',')) }
  $p = Start-Process msiexec.exe -ArgumentList '/i', "`"$($msi.FullName)`"", '/qn', '/norestart' -Wait -PassThru
  if ($p.ExitCode -notin 0, 3010) { throw "msi $($p.ExitCode)" }
  for ($i = 0; $i -lt 15 -and -not (Ready); $i++) { Start-Sleep 1 }
  if (-not (Ready)) { throw 'service' }
  Say '苹果驱动装好了。' 'The Apple driver has been installed.'
  $code = 0
} catch {
  "$(Get-Date) $_" | Out-File "$env:TEMP\PhoneScan-driver.log" -Encoding utf8
  Say "驱动没装上（$_）。请检查网络，稍后在识机里点“安装苹果驱动”再试。" "The driver couldn't be installed ($_). Check your internet connection, then click Install Apple Driver in PhoneScan."
} finally {
  if (Test-Path $dir) { Remove-Item $dir -Recurse -Force -ErrorAction SilentlyContinue }
  if ($Show) { Start-Sleep 4 }
  exit $code
}
