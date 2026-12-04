# ============================================================
# CBCC OS - one-line install for Windows, no red SmartScreen screen
#
<<<<<<< ours
#   irm https://raw.githubusercontent.com/pegasus3009/cbcc-os/main/packaging/windows/get-javis.ps1 | iex
=======
#   irm https://git.javisos.com/javis-os/raw/packaging/windows/get-javis.ps1 | iex
>>>>>>> theirs
#
# Downloads the same CBCCOS-Setup.exe the website links to and opens its wizard.
# Why this avoids "Windows protected your PC": SmartScreen checks files the BROWSER saved
# (they carry a "downloaded from the Internet" mark) and the .exe is not code-signed yet.
# A file PowerShell downloads itself carries no such mark. Claude Code, Antigravity and Grok
# install the same way. Once the .exe is signed (desktop-installers.yml, WINDOWS_CERT_*), the
# normal download stops warning too and this script stays as a shortcut.
#
# Everything runs inside & { } so nothing leaks into the person's PowerShell session.
# ASCII only: Windows PowerShell 5.1 reads text without BOM in the ANSI codepage.
# ============================================================
& {
  $ErrorActionPreference = "Stop"
  $ProgressPreference = "SilentlyContinue"   # the PS 5.1 progress bar makes downloads 10x slower
  [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
<<<<<<< ours
  $url = "https://github.com/pegasus3009/cbcc-os/releases/download/desktop/CBCCOS-Setup.exe"
  $out = Join-Path $env:TEMP "CBCCOS-Setup.exe"
=======
  $url = "https://git.javisos.com/dl/desktop/JavisOS-Setup.exe"
  $out = Join-Path $env:TEMP "JavisOS-Setup.exe"
>>>>>>> theirs
  Write-Host ""
  Write-Host "  CBCC OS: dang tai bo cai... (downloading the installer)" -ForegroundColor Cyan
  try {
    Invoke-WebRequest -Uri $url -OutFile $out -UseBasicParsing
  } catch {
    Write-Host "  Khong tai duoc bo cai: $($_.Exception.Message)" -ForegroundColor Red
    Write-Host "  Kiem tra mang Internet roi chay lai lenh." -ForegroundColor Red
    return
  }
  Write-Host "  Da tai xong, dang mo trinh cai dat CBCC OS... (opening the setup wizard)" -ForegroundColor Green
  Start-Process -FilePath $out
  # The rest happens inside the CBCC OS Setup window, progress included. Say so, or people keep
  # watching this console and think the install is stuck.
  Write-Host "  Moi thu tiep theo hien trong cua so CBCC OS Setup. Co the dong cua so nay." -ForegroundColor Cyan
  Write-Host "  (Everything else shows in the CBCC OS Setup window. You can close this one.)" -ForegroundColor Cyan
}
