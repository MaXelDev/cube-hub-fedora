# Creates the Start menu entry. Its AppUserModelID is the app's own (cubehub/app.py), so Windows
# groups its windows under this entry and it can be pinned to the taskbar.
param($Path, $Target, $Arguments, $Icon)
$shortcut = (New-Object -ComObject WScript.Shell).CreateShortcut($Path)
$shortcut.TargetPath = $Target
$shortcut.Arguments = $Arguments
$shortcut.WorkingDirectory = $env:USERPROFILE
$shortcut.IconLocation = $Icon
$shortcut.Description = 'Tes sessions Claude Code en un coup d''oeil'
$shortcut.Save()
Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
[ComImport, Guid("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IPropertyStore {
    void GetCount(out uint count);
    void GetAt(uint index, out Key key);
    void GetValue(ref Key key, out Value value);
    void SetValue(ref Key key, ref Value value);
    void Commit();
}
[StructLayout(LayoutKind.Sequential, Pack = 4)] struct Key { public Guid id; public uint number; }
[StructLayout(LayoutKind.Sequential)] struct Value { public ushort type; ushort a, b, c; public IntPtr pointer; IntPtr d; }
public static class AppId {
    [DllImport("shell32.dll", CharSet = CharSet.Unicode, PreserveSig = false)]
    static extern void SHGetPropertyStoreFromParsingName(string path, IntPtr context, int flags, ref Guid id, out IPropertyStore store);
    public static void Set(string path, string appId) {
        var interfaceId = typeof(IPropertyStore).GUID;
        IPropertyStore store;
        SHGetPropertyStoreFromParsingName(path, IntPtr.Zero, 2, ref interfaceId, out store);
        var key = new Key { id = new Guid("9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3"), number = 5 };
        var value = new Value { type = 31, pointer = Marshal.StringToCoTaskMemUni(appId) };
        store.SetValue(ref key, ref value);
        store.Commit();
        Marshal.ReleaseComObject(store);
        Marshal.FreeCoTaskMem(value.pointer);
    }
}
'@
[AppId]::Set($Path, 'MaXelDev.CubeHub')
