using System;
using System.Runtime.InteropServices;
using System.Windows.Forms;

namespace Collab {
    // Native Windows folder picker, with typed paths and the Explorer sidebar.
    internal static class ProjectPicker {
        [ComImport, Guid("d57c7288-d4ad-4768-be02-9d969532d960"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
        private interface IFileOpenDialog {
            [PreserveSig] int Show(IntPtr owner);
            void SetFileTypes(uint count, IntPtr filter);
            void SetFileTypeIndex(uint index);
            void GetFileTypeIndex(out uint index);
            void Advise(IntPtr events, out uint result);
            void Unadvise(uint cookie);
            void SetOptions(uint options);
            void GetOptions(out uint options);
            void SetDefaultFolder(IntPtr item);
            void SetFolder(IntPtr item);
            void GetFolder(out IntPtr item);
            void GetCurrentSelection(out IntPtr item);
            void SetFileName([MarshalAs(UnmanagedType.LPWStr)] string name);
            void GetFileName(out IntPtr name);
            void SetTitle([MarshalAs(UnmanagedType.LPWStr)] string title);
            void SetOkButtonLabel([MarshalAs(UnmanagedType.LPWStr)] string label);
            void SetFileNameLabel([MarshalAs(UnmanagedType.LPWStr)] string label);
            void GetResult(out IShellItem item);
        }
        [ComImport, Guid("43826d1e-e718-42ee-bc55-a1e261c37bfe"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
        private interface IShellItem {
            void BindToHandler(IntPtr context, ref Guid handler, ref Guid iid, out IntPtr result);
            void GetParent(out IShellItem parent);
            void GetDisplayName(uint mode, [MarshalAs(UnmanagedType.LPWStr)] out string result);
        }
        internal static string Choose(IntPtr owner,bool english) {
            var type=Type.GetTypeFromCLSID(new Guid("dc1c5a9c-e88a-4dde-a5a1-60f82a20aef7"));
            var dialog=(IFileOpenDialog)Activator.CreateInstance(type);
            try {
                uint options;
                dialog.GetOptions(out options);
                // FOS_PICKFOLDERS | FORCEFILESYSTEM | PATHMUSTEXIST | NOCHANGEDIR | DONTADDTORECENT
                dialog.SetOptions(options | 0x20u | 0x40u | 0x800u | 8u | 0x2000000u);
                dialog.SetTitle(english?"Open project":"打开项目");
                dialog.SetOkButtonLabel(english?"Open":"打开");
                if(Program.Checking) {
                    uint current;
                    dialog.GetOptions(out current);
                    if((current & 0x60u)!=0x60u)throw new InvalidOperationException("Folder mode unavailable");
                    return null;
                }
                int result=dialog.Show(owner);
                if (result==unchecked((int)0x800704c7)) return null;
                Marshal.ThrowExceptionForHR(result);
                IShellItem item;
                dialog.GetResult(out item);
                try {
                    string path;
                    item.GetDisplayName(0x80058000u, out path); // SIGDN_FILESYSPATH
                    return path;
                } finally { Marshal.FinalReleaseComObject(item); }
            } finally { Marshal.FinalReleaseComObject(dialog); }
        }
    }
}
