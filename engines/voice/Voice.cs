using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Speech.AudioFormat;
using System.Speech.Recognition;
using System.Speech.Synthesis;
using System.Threading;

// Offline speech engines that ship with Windows. The microphone is open only during "listen".
static class Voice {
    static string Text(IDictionary<string, object> q, string name) { object v; return q.TryGetValue(name, out v) ? (string)v : null; }

    // The one the user picked, or else whichever hears them best.
    static Microphone Open(IDictionary<string, object> q, Action<string, double> tell = null) {
        var sample = Text(q, "sample");
        object several;
        if (sample != null) return new Microphone(Convert.FromBase64String(sample));
        if (q.TryGetValue("samples", out several)) return Microphone.Best((IDictionary<string, object>)several, tell);
        string mic = Text(q, "mic");
        if (mic != null && Microphone.Names().Contains(mic)) return Microphone.Best(null, tell, mic);
        return Microphone.Best(null, tell);
    }

    static double Loudness(byte[] chunk) {
        int top = 0;
        for (int i = 0; i + 1 < chunk.Length; i += 2) top = Math.Max(top, Math.Abs((int)BitConverter.ToInt16(chunk, i)));
        return top / 32768.0;
    }

    // Listen on every microphone at once, to find the one that hears the user.
    public static void Levels(IDictionary<string, object> q) {
        var open = new Dictionary<string, Microphone>();
        foreach (var name in Microphone.Names().Where(n => n != "").Distinct())
            try { open[name] = new Microphone(null, name); } catch (Control.Refused) {}
        var limit = DateTime.UtcNow.AddSeconds(Convert.ToInt32(q["seconds"]));
        while (DateTime.UtcNow < limit && !Control.Stopped()) Thread.Sleep(40);
        var peaks = open.ToDictionary(p => p.Key, p => Math.Round(p.Value.Peak, 5));
        foreach (var m in open.Values) m.Dispose();
        Control.Emit(new { code = "ok", peaks = peaks });
    }

    // Record one spoken request: starts when speech starts and ends after a pause.
    public static void Record(IDictionary<string, object> q) {
        string used = null;
        using (var microphone = Open(q, (name, level) => used = name ?? used)) {
            Control.Emit(new { listening = true });
            var kept = new MemoryStream();
            var before = new Queue<byte[]>();           // the moment before speech, so no first sound is lost
            var chunk = new byte[3200];                 // 100 ms
            double floor = 1;
            int quiet = 0, spoken = 0;
            var limit = DateTime.UtcNow.AddSeconds(Convert.ToInt32(q["seconds"]));
            while (!Control.Stopped() && DateTime.UtcNow < limit && microphone.Read(chunk, 0, chunk.Length) == chunk.Length) {
                double now = Loudness(chunk);
                if (spoken == 0) floor = Math.Min(floor, Math.Max(now, 0.0005));
                bool speech = now > Math.Max(0.004, floor * 4);
                if (speech) { spoken++; quiet = 0; } else quiet++;
                if (spoken == 0) {
                    before.Enqueue((byte[])chunk.Clone());
                    if (before.Count > 5) before.Dequeue();
                    continue;
                }
                while (before.Count > 0) { var b = before.Dequeue(); kept.Write(b, 0, b.Length); }
                kept.Write(chunk, 0, chunk.Length);
                if (quiet >= 12 && spoken >= 2) break;
            }
            string code = Control.Stopped() ? "stopped" : spoken >= 2 ? "heard" : microphone.Peak < 0.003 ? "mic_silent" : "nothing_heard";
            Control.Emit(new { code = code, peak = Math.Round(microphone.Peak, 5), mic = used,
                pcm = code == "heard" ? Convert.ToBase64String(kept.ToArray()) : "" });
        }
    }

    // A two-way conversation. Out: microphone chunks. In: one base64 chunk of 24 kHz speech per line, or "clear".
    public static void Talk(IDictionary<string, object> q) {
        // Which microphone hears the user, and how loud, for showing it.
        Action<string, double> tell = (name, level) => {
            if (name != null) Control.Emit(new { hearing = name }); else Control.Emit(new { level = Math.Round(level, 2) });
        };
        using (var speaker = new Speaker())
        using (var microphone = Open(q, tell)) {
            var reader = new Thread(() => {
                for (string line; (line = Console.In.ReadLine()) != null; )
                    if (line == "clear") speaker.Clear(); else speaker.Add(Convert.FromBase64String(line));
                speaker.Ended = true;
            }) { IsBackground = true };
            reader.Start();
            var chunk = new byte[3200];
            while (!Control.Stopped() && !speaker.Ended && microphone.Read(chunk, 0, chunk.Length) == chunk.Length) {
                // Without a headset the microphone hears P-Dive too. Only a clearly louder voice interrupts it.
                if (speaker.Playing && Loudness(chunk) < 0.12) Array.Clear(chunk, 0, chunk.Length);
                Control.Emit(new { mic = Convert.ToBase64String(chunk) });
            }
        }
        Control.Emit(new { code = "done" });
    }

    static string[] Strings(object value) { return ((IEnumerable)value).Cast<object>().Select(Convert.ToString).ToArray(); }

    public static void List() {
        using (var s = new SpeechSynthesizer())
            Control.Emit(new { code = "ok",
                speak = s.GetInstalledVoices().Where(v => v.Enabled).Select(v => v.VoiceInfo.Culture.Name).Distinct().ToArray(),
                listen = SpeechRecognitionEngine.InstalledRecognizers().Select(r => r.Culture.Name).Distinct().ToArray() });
    }

    public static void Listen(IDictionary<string, object> q) {
        var info = SpeechRecognitionEngine.InstalledRecognizers().FirstOrDefault(r => r.Culture.TwoLetterISOLanguageName == "en");
        if (info == null) throw new Control.Refused("no_recognizer");
        using (var microphone = Open(q))
        using (var engine = new SpeechRecognitionEngine(info)) {
            engine.LoadGrammar(new Grammar(new GrammarBuilder(new Choices(Strings(q["phrases"]))) { Culture = info.Culture }));
            engine.SetInputToAudioStream(microphone, new SpeechAudioFormatInfo(16000, AudioBitsPerSample.Sixteen, AudioChannel.Mono));
            RecognitionResult heard = null;
            var finished = new ManualResetEvent(false);
            engine.SpeechRecognized += (s, e) => { heard = e.Result; finished.Set(); };
            var limit = DateTime.UtcNow.AddSeconds(Convert.ToInt32(q["seconds"]));
            engine.RecognizeAsync(RecognizeMode.Multiple);
            Control.Emit(new { listening = true });
            string code = null;
            while (code == null) {
                if (finished.WaitOne(40)) code = "heard";
                else if (Control.Stopped()) code = "stopped";
                // The recognizer managed a peak of 0.008 and failed at 0.002 with clean speech.
                else if (DateTime.UtcNow > limit) code = microphone.Peak < 0.003 ? "mic_silent" : "nothing_heard";
            }
            Control.Emit(new { code = code, text = heard == null ? "" : heard.Text,
                confidence = heard == null ? 0 : Math.Round(heard.Confidence, 2), peak = Math.Round(microphone.Peak, 5) });
            microphone.Dispose();       // ends the pending read, or the engine would wait for it
            engine.RecognizeAsyncCancel();
        }
    }

    public static void Speak(IDictionary<string, object> q) {
        using (var s = new SpeechSynthesizer()) {
            var voice = s.GetInstalledVoices().FirstOrDefault(v => v.Enabled &&
                v.VoiceInfo.Culture.TwoLetterISOLanguageName == (string)q["language"]);
            if (voice == null) throw new Control.Refused("no_voice");
            s.SelectVoice(voice.VoiceInfo.Name);
            s.SetOutputToDefaultAudioDevice();
            var speech = s.SpeakAsync((string)q["text"]);
            while (!speech.IsCompleted) {
                if (Control.Stopped()) { s.SpeakAsyncCancelAll(); throw new Control.Refused("stopped"); }
                Thread.Sleep(30);
            }
        }
        Control.Emit(new { code = "done" });
    }
}
