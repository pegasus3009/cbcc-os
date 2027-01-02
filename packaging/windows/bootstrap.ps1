# ============================================================
# CBCC OS - what CBCCOS-Setup.exe runs after it copies its own few files.
#
#   powershell -ExecutionPolicy Bypass -File bootstrap.ps1 [-Dir <folder>] [-LogFile <path>]
#
# Steps: make sure Git exists (winget, else the official Git for Windows installer), clone
# Civi into %USERPROFILE%\CBCCOS (or reuse the clone already there), then hand over to
# install.ps1 -NoStart, which checks and installs Python, Node, the four CLI brains, the venv,
# .env and the login auto-start. The setup wizard opens the app itself on its last page.
#
# Why a GIT CLONE and not a copy of the files inside the .exe: the Update button in the app
# runs server/updater.py, which updates with git fetch + merge and rolls back with git reset.
# A plain copy would install fine and then never update. A clone also means the .exe never
# goes stale: whoever runs it gets the newest release.
#
# Why %USERPROFILE%\CBCCOS and not Program Files: the brain (notes, memory, settings) lives
# inside that folder, so it has to be writable without admin rights, easy to find, and it must
# survive an uninstall.
#
# NO WINDOW OF ITS OWN: the wizard runs this file hidden and shows every line it prints inside
# the Setup window (javis-setup.iss, ExecAndLogOutput). So nothing here may wait on the
# keyboard (the wizard passes -NoPause and standard input is empty), and every outside program
# goes through Invoke-Capped, which waits for that one process and gives up after a time cap.
# Before this, an error waited for Enter in a black window hidden behind the wizard, and the
# wizard looked frozen for good.
#
# ASCII only: Windows PowerShell 5.1 reads a file without BOM in the ANSI codepage.
# ============================================================
param(
  [string]$Dir = (Join-Path $env:USERPROFILE "CBCCOS"),
  [string]$Repo = "https://github.com/pegasus3009/cbcc-os.git",
  [string]$Branch = "main",
  [string]$LogFile = "",
  [switch]$Fresh,
  [switch]$Upgrade,
  [switch]$SkipCli,   # passed on to install.ps1: no third-party CLI installers (wizard task unticked)
  [switch]$NoAutostart,   # passed on to install.ps1: do not start with Windows (wizard task unticked)
  [switch]$NoPause    # never wait for Enter (CI); the wizard run waits so errors stay readable
)

$ErrorActionPreference = "Continue"
# The Windows PowerShell 5.1 progress bar makes Invoke-WebRequest about 10x slower, which
# turned the Git download (65 MB) into a wait that looked like a hang.
$ProgressPreference = "SilentlyContinue"
# UTF-8 without BOM: the wizard reads these lines as UTF-8, and a BOM would show up as a stray
# character at the start of its log.
try { [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false) } catch { }
try { $Host.UI.RawUI.WindowTitle = "CBCC OS - cai dat" } catch { }
if ($LogFile) { try { Start-Transcript -Path $LogFile -Force | Out-Null } catch { } }

function Line($t) { Write-Host $t }
function Step($n, $t) { Write-Host "" ; Write-Host "[$n] $t" -ForegroundColor Cyan }
function Ok($t) { Write-Host "    OK  $t" -ForegroundColor Green }
function Warn($t) { Write-Host "    [!] $t" -ForegroundColor Yellow }
function Err($t) { Write-Host "    [LOI] $t" -ForegroundColor Red }
function Have($cmd) { return [bool](Get-Command $cmd -ErrorAction SilentlyContinue) }

function Refresh-Path {
  $m = [Environment]::GetEnvironmentVariable("Path", "Machine")
  $u = [Environment]::GetEnvironmentVariable("Path", "User")
  $env:PATH = (@($m, $u) | Where-Object { $_ }) -join ";"
  # Git for Windows installed per user lands here and is not always on PATH yet.
  foreach ($g in @((Join-Path $env:ProgramFiles "Git\cmd"), (Join-Path $env:LOCALAPPDATA "Programs\Git\cmd"))) {
    if ((Test-Path $g) -and ($env:PATH -notlike "*$g*")) { $env:PATH = "$env:PATH;$g" }
  }
}

# Runs one outside program and waits for THAT process only, at most $Minutes.
#   - `tool | Out-Null` and `-Wait` also wait for every helper process the tool leaves behind
#     (they hold the output pipe), so one leftover background helper froze the whole setup.
#   - Without a cap, an installer stuck on a question nobody can see never returns.
# -Quiet sends the output to a temp file: winget redraws its progress bar thousands of times.
# Returns the exit code, -1 when the program could not start, -2 when it ran out of time.
function Invoke-Capped {
  param([string]$File, [string]$Arguments, [int]$Minutes = 20, [switch]$Quiet)
  $sp = @{ FilePath = $File; ArgumentList = $Arguments; NoNewWindow = $true; PassThru = $true }
  $tmp = @()
  if ($Quiet) {
    $tmp = @([IO.Path]::GetTempFileName(), [IO.Path]::GetTempFileName())
    $sp.RedirectStandardOutput = $tmp[0]
    $sp.RedirectStandardError = $tmp[1]
  }
  $code = -1
  try {
    $p = Start-Process @sp
    $null = $p.Handle   # PS 5.1 leaves ExitCode empty unless the handle was read before the exit
    if ($p.WaitForExit($Minutes * 60000)) {
      $code = $p.ExitCode
    } else {
      & taskkill.exe /PID $p.Id /T /F 2>&1 | Out-Null
      Warn "Qua $Minutes phut chua xong, da dung buoc nay: $File"
      $code = -2
    }
  } catch {
    Warn "Khong chay duoc $File ($($_.Exception.Message))"
  }
  foreach ($t in $tmp) { Remove-Item $t -Force -ErrorAction SilentlyContinue }
  return $code
}

function Finish($code) {
  if ($LogFile) { try { Stop-Transcript | Out-Null } catch { } }
  if ($code -ne 0) {
    Line ""
    Err "Cai dat chua xong. Doc cac dong mau do o tren de biet thieu gi."
    if ($LogFile) { Line "    Nhat ky: $LogFile" }
    Line "    Sua xong thi chay lai CBCCOS-Setup.exe, cac buoc da xong se duoc bo qua."
    if (-not $NoPause) { Read-Host "Nhan Enter de dong cua so nay" | Out-Null }
  } else {
    Line ""
    Ok "Xong. Lan sau mo Civi bang bieu tuong CBCC OS tren Desktop hoac Start menu."
    if (-not $NoPause) { Start-Sleep -Seconds 3 }
  }
  exit $code
}

Line ""
Line " =========================================="
Line "  CBCC OS - kiem tra va cai nhung gi may con thieu"
Line "  Thu muc cai: $Dir"
Line " =========================================="

# ---------------------------------------------------------------- [A] Git
Step "A" "Kiem tra Git (de nut Cap nhat trong app hoat dong)"
Refresh-Path
if (-not (Have "git")) {
  if (Have "winget") {
    Line "    Chua co Git, dang cai bang winget (1-3 phut)..."
    Line "    Neu Windows hien bang hoi quyen thi bam Yes."
    Invoke-Capped -File (Get-Command winget).Source -Quiet -Arguments "install -e --id Git.Git --source winget --accept-source-agreements --accept-package-agreements" | Out-Null
    Refresh-Path
  }
}
if (-not (Have "git")) {
  # No winget (older Windows 10 without App Installer): the newest official 64-bit installer,
  # silent and per user so it needs no admin rights.
  try {
    Line "    Dang tai Git for Windows (khoang 65 MB)..."
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    $rel = Invoke-RestMethod -Uri "https://api.github.com/repos/git-for-windows/git/releases/latest" -UseBasicParsing -TimeoutSec 60
    $asset = $rel.assets | Where-Object { $_.name -match "^Git-[0-9.]+-64-bit\.exe$" } | Select-Object -First 1
    if ($asset) {
      $out = Join-Path $env:TEMP $asset.name
      Invoke-WebRequest -Uri $asset.browser_download_url -OutFile $out -UseBasicParsing
      if ((Get-AuthenticodeSignature -FilePath $out).Status -ne "Valid") { throw "Chu ky Git khong hop le." }
      Line "    Dang cai Git..."
      Invoke-Capped -File $out -Arguments "/VERYSILENT /NORESTART /NOCANCEL /SP- /SUPPRESSMSGBOXES /CURRENTUSER" | Out-Null
      Refresh-Path
    }
  } catch {
    Warn "Khong tai duoc Git: $($_.Exception.Message)"
  }
}
if (-not (Have "git")) {
  Err "Chua co Git. Cai Git o https://git-scm.com/download/win roi chay lai CBCCOS-Setup.exe."
  Finish 1
}
Ok ((git --version) 2>&1)

# ---------------------------------------------------------------- [B] ma nguon
Step "B" "Tai Civi ve may"
# A silent repair preserves the clone. Interactive setup explicitly chooses
# a fast-forward upgrade or a fresh checkout with the previous folder kept.
$env:GIT_TERMINAL_PROMPT = "0"
try {
  if ($Fresh -and $Upgrade) { throw "Chon mot kieu cai dat." }
  if ($Fresh -and $env:JAVIS_STATE_DIR) { throw "JAVIS_STATE_DIR dang tro toi du lieu ngoai. Kiem tra lai truoc khi cai moi." }
  $port = if ($env:JAVIS_PORT) { [int]$env:JAVIS_PORT } else { 7777 }
  if ([Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().GetActiveTcpListeners().Port -contains $port) {
    throw "Cong $port dang duoc su dung. Dung CBCC OS hoac ung dung dang dung cong nay truoc khi cai."
  }
  $existing = Test-Path -LiteralPath (Join-Path $Dir ".git")
  if ($existing -and -not $Fresh) {
    if ($Upgrade) {
      $origin = git -C $Dir remote get-url origin
      $current = git -C $Dir branch --show-current
      if ($origin -cne $Repo -or $current -cne $Branch) {
        throw "Sai kho hoac nhanh. Kiem tra thu muc $Dir hoac chon cai moi."
      }
      $changes = git -C $Dir status --porcelain --untracked-files=no
      if ($LASTEXITCODE -ne 0 -or $changes) { throw "Ma nguon da sua hoac khong doc duoc. Sao luu va kiem tra $Dir." }
      git -C $Dir fetch --no-tags origin $Branch
      if ($LASTEXITCODE -ne 0) { throw "Khong tai duoc ban moi." }
      git -C $Dir merge-base --is-ancestor HEAD FETCH_HEAD
      if ($LASTEXITCODE -ne 0) { throw "Lich su Git khac nhau. Khong ghi de ban tren may." }
      git -C $Dir merge --ff-only --no-overwrite-ignore FETCH_HEAD
      if ($LASTEXITCODE -ne 0) { throw "Khong the cap nhat an toan." }
      Ok "Da cap nhat, giu nguyen du lieu va tai khoan."
    } else {
      Ok "Da co ban Civi o $Dir, giu nguyen (sua chua)"
    }
  } else {
    $target = $Dir
    if ($Fresh -and (Test-Path -LiteralPath $Dir)) {
      if (-not (Test-Path -LiteralPath (Join-Path $Dir "install.ps1") -PathType Leaf)) {
        throw "Khong nhan dien duoc ban cai o $Dir. Hay kiem tra thu muc."
      }
      $target = "$Dir-new-$([guid]::NewGuid())"
    } elseif ((Test-Path -LiteralPath $Dir) -and (Get-ChildItem -Force -LiteralPath $Dir -ErrorAction Stop | Select-Object -First 1)) {
      throw "Thu muc $Dir da co file nhung khong phai ban Civi tai bang git. Kiem tra truoc khi cai."
    }
    Line "    Dang tai ma nguon Civi (1-2 phut)..."
    git clone --filter=blob:none --branch $Branch $Repo $target
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath (Join-Path $target "install.ps1"))) {
      throw "Khong tai duoc Civi tu $Repo (kiem tra mang Internet)."
    }
    if ($target -ne $Dir) {
      $backup = "$Dir-backup-$(Get-Date -Format yyyyMMdd-HHmmss)"
      [IO.Directory]::Move($Dir, $backup)
      Line "    Ban cu duoc giu tai $backup"
      try { [IO.Directory]::Move($target, $Dir) }
      catch { [IO.Directory]::Move($backup, $Dir); throw }
    }
    Ok "Da tai ve $Dir"
  }
  $version = Get-Content -LiteralPath (Join-Path $Dir "VERSION") -TotalCount 1 -ErrorAction Stop
  Ok "CBCC OS $version"
} catch {
  Err $_.Exception.Message
  Finish 1
}

# ---------------------------------------------------------------- [C] cai dat
Step "C" "Cai Python, Node, cac bo nao AI va thu vien (vai phut, lan dau lau hon)"
$inst = Join-Path $Dir "install.ps1"
$instArgs = "-NoProfile -ExecutionPolicy Bypass -File `"$inst`" -NoStart"
if ($SkipCli) { $instArgs += " -SkipCli" }
if ($NoAutostart) { $instArgs += " -NoAutostart" }
# Not `& powershell ... | Out-Host`: a pipeline waits until the last helper process that
# install.ps1 left behind lets go of the pipe. Invoke-Capped waits for install.ps1 itself, and
# its lines still reach the wizard because the child writes to the same output.
$instCode = Invoke-Capped -File (Join-Path $PSHOME "powershell.exe") -Arguments $instArgs -Minutes 120
if ($instCode -ne 0) {
  Err "Buoc cai dat bao loi (ma $instCode)."
  Finish 1
}

Finish 0
