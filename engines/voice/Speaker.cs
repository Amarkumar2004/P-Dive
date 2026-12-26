using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using System.Threading;

// Plays 24 kHz mono speech as it arrives. Clear() stops at once when the user interrupts.
sealed class Speaker : IDisposable {
    [StructLayout(LayoutKind.Sequential, Pack=1)] struct Format { public ushort tag, channels; public uint rate, bytes; public ushort align, bits, extra; }
    [StructLayout(LayoutKind.Sequential)] struct Header { public IntPtr data; public uint length, recorded; public IntPtr user; public uint flags, loops; public IntPtr next, reserved; }
    [DllImport("winmm.dll")] static extern int waveOutOpen(out IntPtr h, uint device, ref Format f, IntPtr callback, IntPtr instance, uint flags);
    [DllImport("winmm.dll")] static extern int waveOutPrepareHeader(IntPtr h, IntPtr header, int size);
    [DllImport("winmm.dll")] static extern int waveOutUnprepareHeader(IntPtr h, IntPtr header, int size);
    [DllImport("winmm.dll")] static extern int waveOutWrite(IntPtr h, IntPtr header, int size);
    [DllImport("winmm.dll")] static extern int waveOutReset(IntPtr h);
    [DllImport("winmm.dll")] static extern int waveOutClose(IntPtr h);

    static readonly int Size = Marshal.SizeOf(typeof(Header));
    readonly Queue<IntPtr> playing = new Queue<IntPtr>();
    readonly IntPtr handle;
    public volatile bool Ended;

    public Speaker() {
        var f = new Format { tag = 1, channels = 1, rate = 24000, bytes = 48000, align = 2, bits = 16 };
        if (waveOutOpen(out handle, 0xFFFFFFFF, ref f, IntPtr.Zero, IntPtr.Zero, 0) != 0) throw new Control.Refused("no_speaker");
    }

    public bool Playing { get { lock (playing) { Free(false); return playing.Count > 0; } } }

    public void Add(byte[] pcm) {
        lock (playing) {
            Free(false);
            var header = Marshal.AllocHGlobal(Size);
            var data = Marshal.AllocHGlobal(Math.Max(pcm.Length, 1));
            Marshal.Copy(pcm, 0, data, pcm.Length);
            Marshal.StructureToPtr(new Header { data = data, length = (uint)pcm.Length }, header, false);
            waveOutPrepareHeader(handle, header, Size);
            waveOutWrite(handle, header, Size);
            playing.Enqueue(header);
        }
    }

    public void Clear() { lock (playing) { waveOutReset(handle); Free(true); } }

    void Free(bool all) {
        while (playing.Count > 0) {
            var header = (Header)Marshal.PtrToStructure(playing.Peek(), typeof(Header));
            if (!all && (header.flags & 1) == 0) return;
            waveOutUnprepareHeader(handle, playing.Peek(), Size);
            Marshal.FreeHGlobal(header.data);
            Marshal.FreeHGlobal(playing.Dequeue());
        }
    }

    public void Dispose() { Clear(); waveOutClose(handle); }
}
