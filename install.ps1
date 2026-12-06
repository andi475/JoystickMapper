# Joystick Mapper setup: installs the Python packages, creates Start Menu shortcuts
# and checks drivers. Start it with install.bat (double-click).
param(
    [switch]$Xbox,    # also install Xbox 360 controller support without asking
    [switch]$NoXbox   # skip Xbox support without asking
)
$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path

function Write-Step($text) { Write-Host "`n== $text" -ForegroundColor Cyan }

# Python version the installer offers to install when no suitable one is found.
$RecommendedPython = '3.14'

function Get-PythonInfo($exe, $extra = @()) {
    # Errors written by python/pip are expected here (missing version...): only the exit code counts.
    # With 'Stop', Windows PowerShell would treat any stderr line as fatal.
    $ErrorActionPreference = 'Continue'
    try {
        $out = & $exe @extra -c "import sys; print(sys.executable); print('%d.%d' % sys.version_info[:2])" 2>$null
    } catch { return $null }
    if ($LASTEXITCODE -eq 0 -and $out -and $out.Count -ge 2) {
        return @{ Exe = $out[0].Trim(); Version = [version]$out[1].Trim() }
    }
    return $null
}

function Find-Pythons {
    # Every installed Python 3.9+, newest first: all versions the py launcher knows, then python.exe
    # on PATH (but not the Microsoft Store placeholder).
    $found = @()
    $launcher = Get-Command py -ErrorAction SilentlyContinue
    if ($launcher) {
        $found += Get-PythonInfo $launcher.Source @('-3')
        foreach ($m in 20..9) { $found += Get-PythonInfo $launcher.Source @("-3.$m") }
        foreach ($line in @(& $launcher.Source -0p 2>$null)) {
            if ($line -match '([A-Za-z]:\\.*\.exe)\s*$') { $found += Get-PythonInfo $Matches[1] }
        }
    }
    $python = Get-Command python -ErrorAction SilentlyContinue
    if ($python -and $python.Source -notmatch '\\WindowsApps\\') { $found += Get-PythonInfo $python.Source }
    $seen = @{}
    $found | Where-Object { $_ -and $_.Version -ge [version]'3.9' } |
        Sort-Object { $_.Version } -Descending |
        Where-Object { if ($seen[$_.Exe]) { $false } else { $seen[$_.Exe] = $true; $true } }
}

function Test-Packages($py) {
    # True if pip finds ready-made packages (wheels) for this Python. Packages that would have to be
    # compiled (that needs Visual C++ Build Tools) count as missing: brand-new Python versions often
    # have no hidapi wheel yet.
    $ErrorActionPreference = 'Continue'  # pip's "could not find a version" is an expected answer here
    $out = & $py.Exe -m pip install --dry-run --only-binary ':all:' --disable-pip-version-check -q `
        -r (Join-Path $here 'requirements.txt') 2>&1
    if ($LASTEXITCODE -eq 0) { return $true }
    # Name the packages that are missing, e.g. "hidapi".
    $missing = @($out | ForEach-Object { "$_" } |
        Select-String -Pattern 'requirement (\S+)' -AllMatches |
        ForEach-Object { $_.Matches } | ForEach-Object { $_.Groups[1].Value } | Select-Object -Unique)
    if ($missing.Count) { $script:MissingInfo = "no ready-made package for: $($missing -join ', ')" }
    else { $script:MissingInfo = "pip could not install the packages" }
    return $false
}

$script:Checked = @()
function Select-Python {
    $script:Checked = @()
    foreach ($py in @(Find-Pythons)) {
        Write-Host "Checking Python $($py.Version) ($($py.Exe))..."
        if (Test-Packages $py) { Write-Host "  OK" -ForegroundColor Green; return $py }
        Write-Host "  Not usable: $script:MissingInfo (Python $($py.Version) is probably too new for it)." -ForegroundColor Yellow
        $script:Checked += "Python $($py.Version)"
    }
    return $null
}

function Test-InstallManager($launcher) {
    # The Python install manager (the current python.org installer) can add versions with "py install".
    $ErrorActionPreference = 'Continue'
    $null = & $launcher install --help 2>&1
    return $LASTEXITCODE -eq 0
}

Write-Host "Joystick Mapper setup" -ForegroundColor Green

Write-Step "Looking for Python"
$py = Select-Python
if (-not $py) {
    $launcher = Get-Command py -ErrorAction SilentlyContinue
    if ($launcher -and $script:Checked.Count -and (Test-InstallManager $launcher.Source)) {
        Write-Host ""
        Write-Host "Your Python ($($script:Checked -join ', ')) is newer than some packages Joystick Mapper needs."
        Write-Host "Python $RecommendedPython can be installed next to it. Your current Python stays as it is."
        $answer = Read-Host "Install Python $RecommendedPython now? [Y/n]"
        if ($answer -notmatch '^(n|no|nein)$') {
            Write-Step "Installing Python $RecommendedPython"
            & $launcher.Source install $RecommendedPython
            Write-Step "Looking for Python again"
            $py = Select-Python
        }
    }
}
if (-not $py) {
    Write-Host ""
    if ($script:Checked.Count) {
        Write-Host "None of your Python versions ($($script:Checked -join ', ')) can be used." -ForegroundColor Red
        Write-Host "They are too new: some packages Joystick Mapper needs don't support them yet."
    } else {
        Write-Host "Python 3 was not found." -ForegroundColor Red
    }
    Write-Host ""
    Write-Host "To fix it:"
    Write-Host "  1. Install Python $RecommendedPython from https://www.python.org/downloads/windows/"
    Write-Host "     (scroll to 'Python $RecommendedPython', take the 64-bit Windows installer, tick 'Add python.exe to PATH')."
    Write-Host "     It can stay installed next to other Python versions."
    Write-Host "  2. Run install.bat again. It picks the right version by itself."
    exit 1
}
Write-Host "Using $($py.Exe) (Python $($py.Version))"
# play.bat and start_editor.bat use this Python too ("py -3" could pick a newer one without the packages).
Set-Content -Path (Join-Path $here 'python_path.txt') -Value $py.Exe -Encoding ASCII

Write-Step "Installing Python packages"
& $py.Exe -m pip install --disable-pip-version-check --only-binary ':all:' -r (Join-Path $here 'requirements.txt')
if ($LASTEXITCODE -ne 0) { Write-Host "Package installation failed (see above)." -ForegroundColor Red; exit 1 }

if (-not $NoXbox) {
    $wantXbox = $Xbox
    if (-not $Xbox) {
        Write-Host ""
        Write-Host "Optional: virtual Xbox 360 controller output, for games that only accept an Xbox pad."
        $answer = Read-Host "Install Xbox support? [y/N]"
        $wantXbox = $answer -match '^(y|yes|j|ja)$'
    }
    if ($wantXbox) {
        Write-Step "Installing Xbox support (vgamepad)"
        Write-Host "A 'ViGEmBus' driver setup window may open. Install it - or cancel it if ViGEmBus is already installed."
        & $py.Exe -m pip install --disable-pip-version-check vgamepad
        if ($LASTEXITCODE -ne 0) { Write-Host "Xbox support could not be installed (the rest works without it)." -ForegroundColor Yellow }
    }
}

Write-Step "Creating Start Menu shortcuts"
$programs = [Environment]::GetFolderPath('Programs')
$shell = New-Object -ComObject WScript.Shell
$icon = "$env:SystemRoot\System32\joy.cpl,0"
if (Test-Path (Join-Path $here 'Icon.svg')) {
    & $py.Exe (Join-Path $here 'make_icon.py') | Out-Null
}
if (Test-Path (Join-Path $here 'icon.ico')) { $icon = (Join-Path $here 'icon.ico') + ',0' }

# Lets a shortcut carry the same taskbar identity (AppUserModelID) as the editor window,
# so a pinned shortcut and the running window share one taskbar button and the icon.
Add-Type -ErrorAction SilentlyContinue -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
[ComImport, Guid("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IPropertyStore {
    [PreserveSig] int GetCount(out uint count);
    [PreserveSig] int GetAt(uint index, out PropertyKey key);
    [PreserveSig] int GetValue(ref PropertyKey key, out PropVariant value);
    [PreserveSig] int SetValue(ref PropertyKey key, ref PropVariant value);
    [PreserveSig] int Commit();
}
[StructLayout(LayoutKind.Sequential, Pack = 4)]
struct PropertyKey { public Guid fmtid; public uint pid; }
[StructLayout(LayoutKind.Explicit)]
struct PropVariant { [FieldOffset(0)] public ushort vt; [FieldOffset(8)] public IntPtr p; }
public static class ShortcutAppId {
    [DllImport("shell32.dll")]
    static extern int SHGetPropertyStoreFromParsingName([MarshalAs(UnmanagedType.LPWStr)] string path,
        IntPtr bindCtx, int flags, ref Guid riid, [MarshalAs(UnmanagedType.Interface)] out IPropertyStore store);
    public static void Set(string lnkPath, string appId) {
        Guid iid = new Guid("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99");
        IPropertyStore store;
        int hr = SHGetPropertyStoreFromParsingName(lnkPath, IntPtr.Zero, 2, ref iid, out store);  // GPS_READWRITE
        if (hr != 0) Marshal.ThrowExceptionForHR(hr);
        PropertyKey key = new PropertyKey();
        key.fmtid = new Guid("9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3");  // System.AppUserModel.ID
        key.pid = 5;
        PropVariant v = new PropVariant();
        v.vt = 31;  // VT_LPWSTR
        v.p = Marshal.StringToCoTaskMemUni(appId);
        try {
            hr = store.SetValue(ref key, ref v);
            if (hr != 0) Marshal.ThrowExceptionForHR(hr);
            hr = store.Commit();
            if (hr != 0) Marshal.ThrowExceptionForHR(hr);
        } finally {
            Marshal.FreeCoTaskMem(v.p);
            Marshal.ReleaseComObject(store);
        }
    }
}
'@

# Editor: python.exe in a hidden console. (pythonw.exe is avoided on purpose: HidHide
# treats it as a different program, so joysticks allowed for python.exe would be hidden.)
$lnk = $shell.CreateShortcut((Join-Path $programs 'Joystick Mapper.lnk'))
$lnk.TargetPath = "$env:SystemRoot\System32\conhost.exe"
$lnk.Arguments = "--headless `"$($py.Exe)`" `"$(Join-Path $here 'mapper_ui.py')`""
$lnk.WorkingDirectory = $here
$lnk.IconLocation = $icon
$lnk.Description = 'Joystick Mapper - editor'
$lnk.Save()
try { [ShortcutAppId]::Set((Join-Path $programs 'Joystick Mapper.lnk'), 'JoystickMapper.Editor') }
catch { Write-Host "  (could not set the taskbar identity: $($_.Exception.Message))" -ForegroundColor Yellow }
Write-Host "  Joystick Mapper         (editor)"

# Play mode: no window, just a tray icon (status, pause, open editor, quit). Hidden console as above.
$lnk = $shell.CreateShortcut((Join-Path $programs 'Joystick Mapper - Play.lnk'))
$lnk.TargetPath = "$env:SystemRoot\System32\conhost.exe"
$lnk.Arguments = "--headless `"$($py.Exe)`" `"$(Join-Path $here 'mapper_run.py')`""
$lnk.WorkingDirectory = $here
$lnk.IconLocation = $icon
$lnk.Description = 'Joystick Mapper - feed vJoy/Xbox without the editor'
$lnk.Save()
Write-Host "  Joystick Mapper - Play  (runs your saved mapping while you play)"

Write-Step "Checking drivers and devices"
& $py.Exe (Join-Path $here 'check_setup.py')

Write-Host "`nDone. Start 'Joystick Mapper' from the Start Menu." -ForegroundColor Green
