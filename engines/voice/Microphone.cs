using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Text.RegularExpressions;
using System.Threading;

// One microphone (the default unless chosen) as a live 16 kHz mono stream. Audio stays in memory and is dropped once read.
// Peak is measured on the same samples the recognizer gets. Windows' own meters can differ from those.
sealed class Microphone : Stream {
    [StructLayout(LayoutKind.Sequential, Pack=1)] struct Format { public ushort tag, channels; public uint rate, bytes; public ushort align, bits, extra; }
    [StructLayout(LayoutKind.Sequential)] struct Header { public IntPtr data; public uint length, recorded; public IntPtr user; public uint flags, loops; public IntPtr next, reserved; }
    [StructLayout(LayoutKind.Sequential, CharSet=CharSet.Unicode, Pack=4)] struct Caps { public ushort maker, product; public uint version;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst=32)] public string name; public uint formats; public ushort channels, reserved; }
    [DllImport("winmm.dll")] static extern uint waveInGetNumDevs();
    [DllImport("winmm.dll", CharSet=CharSet.Unicode)] static extern int waveInGetDevCapsW(IntPtr device, out Caps caps, int size);
    [DllImport("winmm.dll")] static extern int waveInOpen(out IntPtr h, uint device, ref Format f, IntPtr callback, IntPtr instance, uint flags);
    [DllImport("winmm.dll")] static extern int waveInPrepareHeader(IntPtr h, IntPtr header, int size);
    [DllImport("winmm.dll")] static extern int waveInUnprepareHeader(IntPtr h, IntPtr header, int size);
    [DllImport("winmm.dll")] static extern int waveInAddBuffer(IntPtr h, IntPtr header, int size);
    [DllImport("winmm.dll")] static extern int waveInStart(IntPtr h);
    [DllImport("winmm.dll")] static extern int waveInReset(IntPtr h);
    [DllImport("winmm.dll")] static extern int waveInClose(IntPtr h);

    const int Chunk = 1600, Buffers = 8;        // 50 ms each
    static readonly int Size = Marshal.SizeOf(typeof(Header));
    readonly Queue<byte[]> queue = new Queue<byte[]>();
    readonly Thread worker;
    byte[] current = new byte[0];
    int offset;
    volatile bool closed;
    volatile int loudest;

    readonly Microphone[] ears;                 // when it chooses between several
    readonly Action<string, double> tell;

    public double Peak { get { return ears == null ? loudest / 32768.0 : ears.Max(e => e.Peak); } }

    public static string[] Names() {
        var names = new List<string>();
        for (uint i = 0; i < waveInGetNumDevs(); i++) {
            Caps caps;
            names.Add(waveInGetDevCapsW(new IntPtr((int)i), out caps, Marshal.SizeOf(typeof(Caps))) == 0 ? caps.name : "");
        }
        return names.ToArray();
    }

    // Numbers change when a device is plugged in, so a microphone is chosen by name.
    static uint Number(string name) {
        if (string.IsNullOrEmpty(name)) return 0xFFFFFFFF;
        int i = Array.IndexOf(Names(), name);
        if (i < 0) throw new Control.Refused("no_mic");
        return (uint)i;
    }

    // sample is for tests: known audio instead of the microphone, followed by silence.
    public Microphone(byte[] sample, string name = null) {
        IntPtr handle = IntPtr.Zero;
        var ready = new AutoResetEvent(false);
        if (sample == null) {
            var f = new Format { tag = 1, channels = 1, rate = 16000, bytes = 32000, align = 2, bits = 16 };
            if (waveInOpen(out handle, Number(name), ref f, ready.SafeWaitHandle.DangerousGetHandle(), IntPtr.Zero, 0x50000) != 0)
                throw new Control.Refused("no_mic");
        }
        worker = new Thread(() => { if (sample == null) Record(handle, ready); else Play(sample); }) { IsBackground = true };
        worker.Start();
    }

    // Every microphone that may be the user's own. Windows lists its default first. The others here would hear the PC itself or
    // nothing, and opening a Bluetooth headset's microphone spoils its music.
    static readonly Regex Other = new Regex("stereo mix|droidcam|virtual|cable|voicemeeter|dubbing|headset|hands-?free", RegexOptions.IgnoreCase);

    public static Microphone Best(IDictionary<string, object> samples, Action<string, double> tell, string only = null) {
        var names = samples != null ? samples.Keys.ToArray() : only != null ? new[] { only } : Names().Where((n, i) => n != "" && (i == 0 || !Other.IsMatch(n))).Distinct().ToArray();
        var open = new List<Microphone>();
        var known = new List<string>();
        foreach (var n in names)
            try { open.Add(samples != null ? new Microphone(Convert.FromBase64String((string)samples[n])) : new Microphone(null, n)); known.Add(n); }
            catch (Control.Refused) { }
        if (open.Count == 0) throw new Control.Refused("no_mic");
        return new Microphone(open.ToArray(), known.ToArray(), tell);
    }

    Microphone(Microphone[] several, string[] names, Action<string, double> report) {
        ears = several;
        tell = report ?? ((a, b) => { });
        worker = new Thread(() => Choose(names)) { IsBackground = true };
        worker.Start();
    }

    int Pending { get { lock (queue) return queue.Sum(d => d.Length) + current.Length - offset; } }

    // What one microphone heard lately, in steps of 100 ms.
    sealed class Ear {
        public readonly Queue<byte[]> Last = new Queue<byte[]>();       // the second before it was chosen, so no first word is lost
        readonly Queue<double> levels = new Queue<double>(), recent = new Queue<double>();
        public double Floor = 1, Level, Weight = 1;

        public void Hear(byte[] chunk) {
            double sum = 0;
            for (int i = 0; i + 1 < chunk.Length; i += 2) { double v = BitConverter.ToInt16(chunk, i) / 32768.0; sum += v * v; }
            Level = Math.Sqrt(sum * 2 / chunk.Length);
            Last.Enqueue(chunk);
            if (Last.Count > 10) Last.Dequeue();
            levels.Enqueue(Level);
            if (levels.Count > 50) levels.Dequeue();
            recent.Enqueue(Level);
            if (recent.Count > 8) recent.Dequeue();
            var sorted = levels.OrderBy(v => v).ToArray();
            Floor = Math.Max(sorted[sorted.Length / 5], 0.0002);
        }

        public bool Loud(double level) { return level > Math.Max(0.0012, Floor * 3); }
        public int Speech { get { return recent.Count(Loud); } }        // of the last 8 steps
        public double Score { get { return recent.Where(Loud).Sum(v => Math.Min(v / Floor, 60)) * Weight; } }
    }

    void Choose(string[] names) {
        // The Windows default comes first and is what the user expects. The others are for when it does not hear them.
        var heard = names.Select((n, i) => new Ear { Weight = i == 0 ? 2 : Regex.IsMatch(n, "head|jack|usb", RegexOptions.IgnoreCase) ? 1.5 : 1 }).ToArray();
        int chosen = ears.Length == 1 ? 0 : -1;
        double voice = 0, gain = 1;
        var alive = DateTime.UtcNow;
        while (!closed) {
            bool step = false;
            for (int i = 0; i < ears.Length; i++)
                while (ears[i].Pending >= 3200) {
                    var chunk = new byte[3200];
                    if (ears[i].Read(chunk, 0, 3200) != 3200) break;
                    heard[i].Hear(chunk);
                    if (i == chosen) { Send(chunk, heard[i], ref voice, ref gain); step = true; alive = DateTime.UtcNow; }
                    else if (chosen < 0 && i == 0) step = true;
                }
            int best = Enumerable.Range(0, ears.Length).OrderByDescending(i => heard[i].Score).First();
            bool gone = chosen >= 0 && DateTime.UtcNow - alive > TimeSpan.FromSeconds(1.5);       // unplugged
            if (best != chosen && heard[best].Speech >= 4 && (chosen < 0 || gone
                    || (heard[chosen].Speech < 2 && heard[best].Speech >= 6) || heard[best].Score > heard[chosen].Score * 3)) {
                bool fresh = chosen < 0 || heard[chosen].Speech < 2;
                chosen = best;
                voice = 0;
                alive = DateTime.UtcNow;
                tell(names[chosen], -1);
                if (fresh) foreach (var chunk in heard[chosen].Last.ToArray()) Send(chunk, heard[chosen], ref voice, ref gain);
            } else if (chosen < 0 && step) Add(new byte[3200]);
            if (!step) Thread.Sleep(10);
        }
        foreach (var e in ears) e.Dispose();
    }

    // A quiet microphone is made louder, slowly, by what the voice needs, and the less the more it hums.
    void Send(byte[] chunk, Ear ear, ref double voice, ref double gain) {
        int top = 0;
        double sum = 0;
        for (int i = 0; i + 1 < chunk.Length; i += 2) { int v = BitConverter.ToInt16(chunk, i); top = Math.Max(top, Math.Abs(v)); sum += (double)v * v; }
        double peak = top / 32768.0;
        bool loud = ear.Loud(Math.Sqrt(sum * 2 / chunk.Length) / 32768);
        if (loud) voice = Math.Max(peak, voice * 0.97);
        double target = voice == 0 ? 1 : Math.Max(1, Math.Min(Math.Max(4, Math.Min(40, 0.01 / ear.Floor)), 0.35 / voice)), from = voice > 0 && gain == 1 ? target : gain;
        gain = from + (target - from) * 0.25;
        if (gain * peak > 0.97) gain = from = Math.Max(1, 0.97 / peak);
        var made = new byte[chunk.Length];
        for (int i = 0; i + 1 < chunk.Length; i += 2) {
            double g = from + (gain - from) * i / chunk.Length, v = BitConverter.ToInt16(chunk, i) * g;
            short s = (short)Math.Max(-32768, Math.Min(32767, Math.Round(v)));
            made[i] = (byte)s;
            made[i + 1] = (byte)(s >> 8);
        }
        tell(null, loud ? Math.Min(1, peak * gain) : 0);
        Add(made);
    }

    void Add(byte[] data) {
        for (int i = 0; i + 1 < data.Length; i += 2) loudest = Math.Max(loudest, Math.Abs((int)BitConverter.ToInt16(data, i)));
        lock (queue) { queue.Enqueue(data); Monitor.PulseAll(queue); }
    }

    void Play(byte[] sample) {
        for (int at = 0; !closed; at += Chunk) {
            var data = new byte[Chunk];
            if (at < sample.Length) Buffer.BlockCopy(sample, at, data, 0, Math.Min(Chunk, sample.Length - at));
            Add(data);
            Thread.Sleep(20);
        }
    }

    void Record(IntPtr handle, AutoResetEvent ready) {
        var headers = new IntPtr[Buffers];
        for (int i = 0; i < Buffers; i++) {
            headers[i] = Marshal.AllocHGlobal(Size);
            Marshal.StructureToPtr(new Header { data = Marshal.AllocHGlobal(Chunk), length = Chunk }, headers[i], false);
            waveInPrepareHeader(handle, headers[i], Size);
            waveInAddBuffer(handle, headers[i], Size);
        }
        waveInStart(handle);
        for (int next = 0; !closed; ) {
            var header = (Header)Marshal.PtrToStructure(headers[next], typeof(Header));
            if ((header.flags & 1) == 0) { ready.WaitOne(100); continue; }
            var data = new byte[header.recorded];
            Marshal.Copy(header.data, data, 0, data.Length);
            Add(data);
            waveInAddBuffer(handle, headers[next], Size);
            next = (next + 1) % Buffers;
        }
        waveInReset(handle);
        foreach (var h in headers) {
            waveInUnprepareHeader(handle, h, Size);
            Marshal.FreeHGlobal(((Header)Marshal.PtrToStructure(h, typeof(Header))).data);
            Marshal.FreeHGlobal(h);
        }
        waveInClose(handle);
    }

    public override int Read(byte[] buffer, int start, int count) {
        int done = 0;
        while (done < count) {
            if (offset == current.Length) {
                lock (queue) {
                    while (queue.Count == 0 && !closed) Monitor.Wait(queue, 100);
                    if (closed) return done;
                    current = queue.Dequeue();
                    offset = 0;
                }
            }
            int n = Math.Min(count - done, current.Length - offset);
            Buffer.BlockCopy(current, offset, buffer, start + done, n);
            offset += n;
            done += n;
        }
        return done;
    }

    protected override void Dispose(bool disposing) {
        closed = true;
        lock (queue) Monitor.PulseAll(queue);
        worker.Join(1000);
        base.Dispose(disposing);
    }

    public override bool CanRead { get { return true; } }
    public override bool CanSeek { get { return false; } }
    public override bool CanWrite { get { return false; } }
    public override long Length { get { return -1; } }
    public override long Position { get { return 0; } set {} }
    public override void Flush() {}
    public override long Seek(long offset, SeekOrigin origin) { return 0; }
    public override void SetLength(long value) {}
    public override void Write(byte[] buffer, int offset, int count) { throw new NotSupportedException(); }
}
