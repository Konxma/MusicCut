param($py='python')
$ErrorActionPreference='Stop'
$base=$PSScriptRoot
& $py "$base\package.py"
if($LASTEXITCODE){throw 'Packaging failed'}
$dir=New-Item -ItemType Directory -Force -Path (Join-Path $PSScriptRoot 'dist')
$out=Join-Path $dir.FullName 'MusicCut.exe'
& 'C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe' /nologo /target:winexe /platform:x64 /optimize+ "/win32icon:$base\MusicCut.ico" "/resource:$base\payload.zip,MusicCut.Payload" /reference:System.IO.Compression.dll /reference:System.Windows.Forms.dll /reference:System.Drawing.dll "/out:$out" "$base\Launcher.cs" "$base\PayloadVersion.cs"
if($LASTEXITCODE){throw 'Compilation failed'}
$env:MUSICCUT_CACHE_ROOT=Join-Path $base 'verify-cache'
$env:MUSICCUT_PREFS=Join-Path $base 'verify-cache\isolated\prefs.json'
$p=Start-Process -FilePath $out -ArgumentList '--verify' -WindowStyle Hidden -PassThru -Wait
Get-Content "$env:MUSICCUT_CACHE_ROOT\verify.txt" | Select-String '^Ran |^OK|FAIL|ERROR'
if($p.ExitCode){throw 'Tests failed'}
& "$base\test_launcher.ps1" -Exe $out
