# Joystick Mapper setup: installs the Python packages, creates Start Menu shortcuts
# and checks drivers. Start it with install.bat (double-click).
param(
    [switch]$Xbox,    # also install Xbox 360 controller support without asking
    [switch]$NoXbox   # skip Xbox support without asking
)
$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path

function Write-Step($text) { Write-Host "`n== $text" -ForegroundColor Cyan }

function Find-Python {
    # Prefer the py launcher, then python.exe (but not the Microsoft Store placeholder).
    $candidates = @()
    $launcher = Get-Command py -ErrorAction SilentlyContinue
    if ($launcher) { $candidates += , @($launcher.Source, '-3') }
    $python = Get-Command python -ErrorAction SilentlyContinue
    if ($python -and $python.Source -notmatch '\\WindowsApps\\') { $candidates += , @($python.Source) }
    foreach ($c in $candidates) {
        $exe = $c[0]
        $extra = @($c | Select-Object -Skip 1)
        try {
            $out = & $exe @extra -c "import sys; print(sys.executable); print('%d.%d' % sys.version_info[:2])" 2>$null
        } catch { continue }
        if ($LASTEXITCODE -eq 0 -and $out -and $out.Count -ge 2) {
            return @{ Exe = $out[0].Trim(); Version = [version]$out[1].Trim() }
        }
    }
    return $null
}

Write-Host "Joystick Mapper setup" -ForegroundColor Green

Write-Step "Looking for Python"
$py = Find-Python
if (-not $py) {
    Write-Host "Python 3 was not found." -ForegroundColor Red
    Write-Host "Install it from https://www.python.org/downloads/windows/ (tick 'Add python.exe to PATH'),"
    Write-Host "then run install.bat again."
    exit 1
}
if ($py.Version -lt [version]'3.9') {
    Write-Host "Python $($py.Version) is too old - please install Python 3.9 or newer." -ForegroundColor Red
    exit 1
}
Write-Host "Using $($py.Exe) (Python $($py.Version))"

Write-Step "Installing Python packages"
& $py.Exe -m pip install --disable-pip-version-check -r (Join-Path $here 'requirements.txt')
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
