# 一键使用 Windows 自带 C# 编译器生成无黑框、带高清图标的原生 .exe 启动器
$ErrorActionPreference = "Stop"
$baseDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$pyw = (Get-Command pythonw.exe).Source
$csc = "C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
$ico = Join-Path $baseDir "assets\app_icon.ico"

if (-not (Test-Path $csc)) {
    Write-Error "未找到 .NET Framework 4.0 编译器 ($csc)"
}

function Build-Launcher($outName, $scriptName, $asAdmin) {
    $verbCode = if ($asAdmin) { 'UseShellExecute = true, Verb = "runas"' } else { 'UseShellExecute = false, CreateNoWindow = true' }
    $cs = @"
using System;
using System.Diagnostics;
using System.IO;
class Program {
    static void Main() {
        string dir = AppDomain.CurrentDomain.BaseDirectory;
        var psi = new ProcessStartInfo {
            FileName = @"$pyw",
            Arguments = "\"" + Path.Combine(dir, "$scriptName") + "\"",
            WorkingDirectory = dir,
            $verbCode
        };
        try { Process.Start(psi); } catch { }
    }
}
"@
    $tmp = Join-Path $env:TEMP ("glimmer_" + [guid]::NewGuid().ToString("N") + ".cs")
    [System.IO.File]::WriteAllText($tmp, $cs, [System.Text.Encoding]::UTF8)
    & $csc /nologo /target:winexe /optimize+ "/win32icon:$ico" "/out:$(Join-Path $baseDir $outName)" $tmp
    Remove-Item $tmp -Force -ErrorAction SilentlyContinue
}

Build-Launcher "微光点击.exe" "main.py" $false
Build-Launcher "微光点击_管理员版.exe" "main.py" $true
Build-Launcher "微光点击_极简版.exe" "auto_clicker.py" $false

Write-Host "已成功生成：微光点击.exe、微光点击_管理员版.exe、微光点击_极简版.exe" -ForegroundColor Green
