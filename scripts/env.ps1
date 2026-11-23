# Puts GHDL on the PATH for the current PowerShell session (Windows only).
#
# Usage:   . .\scripts\env.ps1                       (default location)
#          . .\scripts\env.ps1 -GhdlHome D:\ghdl
#
# cocotb's VPI library needs libghdlvpi.dll, which lives in GHDL's lib folder,
# not in bin. Without lib on the PATH, GHDL fails with
# "cannot load VPI module ...cocotbvpi_ghdl.dll". It took me a while to find.

param(
    [string]$GhdlHome = "$env:USERPROFILE\tools\ghdl-6.0.0"
)

if (-not (Test-Path "$GhdlHome\bin\ghdl.exe")) {
    throw "ghdl.exe not found under $GhdlHome\bin. Pass -GhdlHome <folder>."
}
$env:PATH = "$GhdlHome\bin;$GhdlHome\lib;$env:PATH"
& "$GhdlHome\bin\ghdl.exe" --version | Select-Object -First 1
