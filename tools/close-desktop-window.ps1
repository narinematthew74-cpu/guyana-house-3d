param([Parameter(Mandatory=$true)][int]$TargetProcessId)
$ErrorActionPreference = 'Stop'
Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
using System.Text;
public static class DesktopCloseTest {
    public delegate bool Callback(IntPtr window, IntPtr data);
    [DllImport("user32.dll")] static extern bool EnumWindows(Callback callback, IntPtr data);
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr window, out uint process);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern int GetWindowTextW(IntPtr window, StringBuilder text, int count);
    [DllImport("user32.dll")] static extern bool PostMessageW(IntPtr window, uint message, IntPtr w, IntPtr l);
    public static bool Close(int target) {
        bool sent = false;
        EnumWindows((window, data) => {
            uint process; GetWindowThreadProcessId(window, out process);
            var title = new StringBuilder(256); GetWindowTextW(window, title, title.Capacity);
            if (process == target && title.ToString() == "GuyanaHouse 3D") { sent |= PostMessageW(window, 0x0010, IntPtr.Zero, IntPtr.Zero); }
            return true;
        }, IntPtr.Zero);
        return sent;
    }
}
'@
if (-not [DesktopCloseTest]::Close($TargetProcessId)) { throw 'No native application window was found.' }
