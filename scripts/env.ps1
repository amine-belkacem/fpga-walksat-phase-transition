# Puts GHDL (and optionally gcc) on the PATH for the current PowerShell session.
#
# Usage:   . .\scripts\env.ps1                                   (default locations)
#          . .\scripts\env.ps1 -GhdlHome D:\ghdl -GccHome D:\mingw64
#
# cocotb's VPI library needs libghdlvpi.dll, which lives in GHDL's lib folder,
# not in bin. Without lib on the PATH, GHDL fails with
# "cannot load VPI module ...cocotbvpi_ghdl.dll". It took me a while to find.

param(
    [string]$GhdlHome = "$env:USERPROFILE\tools\ghdl-6.0.0",
    [string]$GccHome = "$env:USERPROFILE\tools\winlibs-gcc-16.2\mingw64"
)

if (-not (Test-Path "$GhdlHome\bin\ghdl.exe")) {
    throw "ghdl.exe not found under $GhdlHome\bin. Pass -GhdlHome <folder>."
}
$env:PATH = "$GhdlHome\bin;$GhdlHome\lib;$env:PATH"
& "$GhdlHome\bin\ghdl.exe" --version | Select-Object -First 1

if (Test-Path "$GccHome\bin\gcc.exe") {
    $env:PATH = "$GccHome\bin;$env:PATH"
    & "$GccHome\bin\gcc.exe" --version | Select-Object -First 1
} else {
    Write-Warning "gcc not found under $GccHome\bin; the C solver cannot be built. Pass -GccHome <folder>."
}
