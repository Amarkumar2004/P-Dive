using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;

// Microphone facts and the loudness of the speaker, from Windows Core Audio. Never opens a recording stream.
static class Audio {
    [ComImport, Guid("BCDE0395-E52F-467C-8E3D-C4579291692E")] class Enumerator {}

    [ComImport, Guid("A95664D2-9614-4F35-A746-DE8DB63617E6"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IEnumerator {
        [PreserveSig] int EnumAudioEndpoints(int flow, int states, out ICollection list);
        [PreserveSig] int GetDefaultAudioEndpoint(int flow, int role, out IDevice device);
    }
    [ComImport, Guid("0BD7A1BE-7A1A-44DB-8397-CC5392387B5E"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface ICollection {
        [PreserveSig] int GetCount(out uint count);
        [PreserveSig] int Item(uint index, out IDevice device);
    }
    [ComImport, Guid("D666063F-1587-4E43-81F1-B948E807363F"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IDevice {
        [PreserveSig] int Activate(ref Guid iid, int context, IntPtr p, [MarshalAs(UnmanagedType.IUnknown)] out object o);
        [PreserveSig] int OpenPropertyStore(int access, out IStore store);
        [PreserveSig] int GetId([MarshalAs(UnmanagedType.LPWStr)] out string id);
        [PreserveSig] int GetState(out int state);
    }
    [ComImport, Guid("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IStore {
        [PreserveSig] int GetCount(out int count);
        [PreserveSig] int GetAt(int index, out PropertyKey key);
        [PreserveSig] int GetValue(ref PropertyKey key, out Variant value);
    }
    [ComImport, Guid("5CDF2C82-841E-4546-9722-0CF74078229A"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IVolume {
        [PreserveSig] int RegisterControlChangeNotify(IntPtr p);
        [PreserveSig] int UnregisterControlChangeNotify(IntPtr p);
        [PreserveSig] int GetChannelCount(out uint n);
        [PreserveSig] int SetMasterVolumeLevel(float level, IntPtr context);
        [PreserveSig] int SetMasterVolumeLevelScalar(float level, IntPtr context);
        [PreserveSig] int GetMasterVolumeLevel(out float level);
        [PreserveSig] int GetMasterVolumeLevelScalar(out float level);
        [PreserveSig] int SetChannelVolumeLevel(uint channel, float level, IntPtr context);
        [PreserveSig] int SetChannelVolumeLevelScalar(uint channel, float level, IntPtr context);
        [PreserveSig] int GetChannelVolumeLevel(uint channel, out float level);
        [PreserveSig] int GetChannelVolumeLevelScalar(uint channel, out float level);
        [PreserveSig] int SetMute([MarshalAs(UnmanagedType.Bool)] bool mute, IntPtr context);
        [PreserveSig] int GetMute([MarshalAs(UnmanagedType.Bool)] out bool mute);
    }
    [StructLayout(LayoutKind.Sequential, Pack=4)] struct PropertyKey { public Guid id; public int pid; }
    [StructLayout(LayoutKind.Sequential)] struct Variant { public ushort vt, a, b, c; public IntPtr p, q; }
    [DllImport("ole32.dll")] static extern int PropVariantClear(ref Variant value);

    const int Capture = 1, Active = 1, AllStates = 15;

    static string Name(IDevice device) {
        IStore store;
        if (device.OpenPropertyStore(0, out store) != 0) return "";
        var key = new PropertyKey { id = new Guid("A45C254E-DF1C-4EFD-8020-67D146A850E0"), pid = 14 };
        Variant value;
        if (store.GetValue(ref key, out value) != 0) return "";
        var name = value.vt == 31 ? Marshal.PtrToStringUni(value.p) : "";
        PropVariantClear(ref value);
        return name;
    }

    static IVolume Volume(IDevice device) {
        var iid = typeof(IVolume).GUID;
        object o;
        return device.Activate(ref iid, 23, IntPtr.Zero, out o) == 0 ? (IVolume)o : null;
    }

    static IDevice Default(IEnumerator all) {
        IDevice device;
        return all.GetDefaultAudioEndpoint(Capture, 0, out device) == 0 ? device : null;
    }

    public static void Read() {
        var all = (IEnumerator)new Enumerator();
        string preferred = "";
        var main = Default(all);
        if (main != null) main.GetId(out preferred);
        ICollection list;
        uint count;
        var devices = new List<object>();
        if (all.EnumAudioEndpoints(Capture, AllStates, out list) != 0 || list.GetCount(out count) != 0)
            throw new Control.Refused("unavailable");
        for (uint i = 0; i < count; i++) {
            IDevice device;
            string id;
            int state;
            bool muted = false;
            float level = -1;
            if (list.Item(i, out device) != 0 || device.GetId(out id) != 0 || device.GetState(out state) != 0) continue;
            var volume = state == Active ? Volume(device) : null;
            if (volume != null) { volume.GetMute(out muted); volume.GetMasterVolumeLevelScalar(out level); }
            devices.Add(new { name = Name(device), state = state, muted = muted,
                level = level < 0 ? -1 : (int)Math.Round(level*100), preferred = id == preferred });
        }
        Control.Emit(new { code = "ok", devices = devices });
    }

    // What the volume keys change: the speaker in use. Without "percent" or "mute" it only reads.
    public static void Loudness(IDictionary<string, object> q) {
        IDevice device;
        var volume = ((IEnumerator)new Enumerator()).GetDefaultAudioEndpoint(0, 1, out device) == 0 ? Volume(device) : null;
        if (volume == null) throw new Control.Refused("unavailable");
        object value;
        if (q.TryGetValue("percent", out value) && value != null) {
            Control.Emit(new { acting = true });
            volume.SetMasterVolumeLevelScalar(Math.Max(0, Math.Min(100, Convert.ToInt32(value)))/100f, IntPtr.Zero);
            if (Convert.ToInt32(value) > 0) volume.SetMute(false, IntPtr.Zero);
        }
        if (q.TryGetValue("mute", out value) && value != null) {
            Control.Emit(new { acting = true });
            volume.SetMute((bool)value, IntPtr.Zero);
        }
        float level;
        bool muted;
        if (volume.GetMasterVolumeLevelScalar(out level) != 0 || volume.GetMute(out muted) != 0) throw new Control.Refused("unavailable");
        Control.Emit(new { code = "done", level = (int)Math.Round(level*100), muted = muted });
    }

    public static void Unmute() {
        var device = Default((IEnumerator)new Enumerator());
        var volume = device == null ? null : Volume(device);
        bool muted;
        if (volume == null || volume.GetMute(out muted) != 0) throw new Control.Refused("unavailable");
        if (!muted) { Control.Emit(new { code = "done", verified = true }); return; }
        if (Control.Stopped()) throw new Control.Refused("stopped");
        Control.Emit(new { acting = true });
        int result = volume.SetMute(false, IntPtr.Zero);
        volume.GetMute(out muted);
        Control.Emit(new { code = result < 0 ? "error" : "done", verified = !muted });
    }
}
