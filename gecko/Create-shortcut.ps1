param(
    [string]$BrowserDirectory = $PSScriptRoot,
    [string]$ShortcutDirectory = [Environment]::GetFolderPath('Programs')
)
$ErrorActionPreference = 'Stop'
$browser = (Resolve-Path -LiteralPath $BrowserDirectory).Path
$executable = Join-Path $browser 'Minefox.exe'
if (-not (Test-Path -LiteralPath $executable -PathType Leaf)) { throw 'Minefox.exe is missing' }
$shortcut = Join-Path $ShortcutDirectory 'Minefox.lnk'
New-Item -ItemType Directory -Force -Path $ShortcutDirectory | Out-Null
if (Test-Path -LiteralPath $shortcut) {
    $existing = (New-Object -ComObject WScript.Shell).CreateShortcut($shortcut)
    if ($existing.TargetPath -ne $executable) { throw 'A different Minefox shortcut already exists. It was left unchanged.' }
}
if (-not ('MinefoxShortcut' -as [type])) {
    Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
using System.Runtime.InteropServices.ComTypes;
using System.Text;
[ComImport, Guid("00021401-0000-0000-C000-000000000046")] class MinefoxShellLink {}
[ComImport, Guid("000214F9-0000-0000-C000-000000000046"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IMinefoxShellLink {
 void GetPath(StringBuilder p,int c,IntPtr d,uint f); void GetIDList(out IntPtr p); void SetIDList(IntPtr p);
 void GetDescription(StringBuilder p,int c); void SetDescription([MarshalAs(UnmanagedType.LPWStr)] string p);
 void GetWorkingDirectory(StringBuilder p,int c); void SetWorkingDirectory([MarshalAs(UnmanagedType.LPWStr)] string p);
 void GetArguments(StringBuilder p,int c); void SetArguments([MarshalAs(UnmanagedType.LPWStr)] string p);
 void GetHotkey(out short p); void SetHotkey(short p); void GetShowCmd(out int p); void SetShowCmd(int p);
 void GetIconLocation(StringBuilder p,int c,out int i); void SetIconLocation([MarshalAs(UnmanagedType.LPWStr)] string p,int i);
 void SetRelativePath([MarshalAs(UnmanagedType.LPWStr)] string p,uint r); void Resolve(IntPtr w,uint f);
 void SetPath([MarshalAs(UnmanagedType.LPWStr)] string p);
}
[StructLayout(LayoutKind.Sequential)] struct MinefoxPropertyKey { public Guid format; public uint id; }
[StructLayout(LayoutKind.Explicit, Size=24)] struct MinefoxVariant {
 [FieldOffset(0)] public ushort type; [FieldOffset(8)] public IntPtr value;
}
[ComImport, Guid("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IMinefoxPropertyStore {
 void GetCount(out uint c); void GetAt(uint i,out MinefoxPropertyKey k);
 void GetValue(ref MinefoxPropertyKey k,out MinefoxVariant v);
 void SetValue(ref MinefoxPropertyKey k,ref MinefoxVariant v); void Commit();
}
public static class MinefoxShortcut {
 [DllImport("ole32.dll")] static extern int PropVariantClear(ref MinefoxVariant v);
 public static void Create(string file,string target,string directory) {
  object link=new MinefoxShellLink();
  try {
   var shell=(IMinefoxShellLink)link; shell.SetPath(target);shell.SetWorkingDirectory(directory);
   shell.SetDescription("Minefox browser");shell.SetIconLocation(target,0);shell.SetShowCmd(1);
   var store=(IMinefoxPropertyStore)link;
   var key=new MinefoxPropertyKey {format=new Guid("9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3"),id=5};
   var value=new MinefoxVariant {type=31,value=Marshal.StringToCoTaskMemUni("Minefox.Desktop")};
   try {store.SetValue(ref key,ref value);store.Commit();} finally {PropVariantClear(ref value);}
   ((IPersistFile)link).Save(file,false);
  } finally {Marshal.FinalReleaseComObject(link);}
 }
}
'@
}
[MinefoxShortcut]::Create($shortcut, $executable, $browser)
Write-Output "Created Minefox shortcut: $shortcut"
