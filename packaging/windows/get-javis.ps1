# CBCC OS Setup launcher. Require a matching release checksum and valid Authenticode signature.
# Everything runs inside & { } so nothing leaks into the person's PowerShell session.
# ASCII only: Windows PowerShell 5.1 reads text without BOM in the ANSI codepage.
# ============================================================
& {
  $ErrorActionPreference = "Stop"
  $ProgressPreference = "SilentlyContinue"   # the PS 5.1 progress bar makes downloads 10x slower
  [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
  $url = "https://github.com/pegasus3009/cbcc-os/releases/download/desktop/CBCCOS-Setup.exe"
  $out = Join-Path $env:TEMP "CBCCOS-Setup.exe"
  Write-Host ""
  Write-Host "  CBCC OS: dang tai bo cai... (downloading the installer)" -ForegroundColor Cyan
  try {
    Invoke-WebRequest -Uri $url -OutFile $out -UseBasicParsing
  } catch {
    Write-Host "  Khong tai duoc bo cai: $($_.Exception.Message)" -ForegroundColor Red
    Write-Host "  Kiem tra mang Internet roi chay lai lenh." -ForegroundColor Red
    return
  }
  $digest = (Invoke-WebRequest -Uri "$url.sha256" -UseBasicParsing).Content
  if ($digest -is [byte[]]) { $digest = [Text.Encoding]::ASCII.GetString($digest) }
  if ($digest.Trim() -notmatch '^([a-f0-9]{64})  CBCCOS-Setup[.]exe$' -or
      (Get-FileHash -LiteralPath $out -Algorithm SHA256).Hash -ne $Matches[1]) { throw "Sai SHA-256." }
  if ((Get-AuthenticodeSignature -FilePath $out).Status -ne "Valid") {
    throw "Khong tu chay bo cai khi chua xac minh duoc chu ky so."
  }
  Write-Host "  Da tai xong, dang mo trinh cai dat CBCC OS... (opening the setup wizard)" -ForegroundColor Green
  Start-Process -FilePath $out
  # The rest happens inside the CBCC OS Setup window, progress included. Say so, or people keep
  # watching this console and think the install is stuck.
  Write-Host "  Moi thu tiep theo hien trong cua so CBCC OS Setup. Co the dong cua so nay." -ForegroundColor Cyan
  Write-Host "  (Everything else shows in the CBCC OS Setup window. You can close this one.)" -ForegroundColor Cyan
}
