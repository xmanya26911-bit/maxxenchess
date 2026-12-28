# Source this file to add D:\MAXXENCHESS portable tools to the current PowerShell session:
#   . D:\MAXXENCHESS\scripts\env.ps1

$env:MAXXEN_HOME = "D:\MAXXENCHESS"
$env:MAXXEN_LAKE = "H:\MAXXENCHESS"
$env:MAXXEN_TOOLS = "D:\MAXXENCHESS\tools"

$paths = @(
    "D:\MAXXENCHESS\tools\cmake\bin",
    "D:\MAXXENCHESS\tools\ninja",
    "D:\MAXXENCHESS\tools\mingw64\bin",
    "D:\MAXXENCHESS\build"
) | Where-Object { Test-Path $_ }

foreach ($p in $paths) {
    if ($env:PATH -notlike "*$p*") {
        $env:PATH = "$p;$env:PATH"
    }
}
Write-Host "MAXXEN env loaded. g++/cmake/ninja available: cmake=$([bool](Get-Command cmake -ErrorAction SilentlyContinue)) ninja=$([bool](Get-Command ninja -ErrorAction SilentlyContinue)) g++=$([bool](Get-Command g++ -ErrorAction SilentlyContinue))"
