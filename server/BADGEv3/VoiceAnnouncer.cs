using System;
using System.Collections.Concurrent;
using System.IO;
using System.Runtime.InteropServices;
using System.Speech.AudioFormat;
using System.Speech.Synthesis;
using System.Threading;

namespace BADGEv3;

internal sealed class VoiceAnnouncer : IDisposable
{
    public const int SampleRate = 12000;
    private const uint SoundMemory = 4u;
    private const uint SoundNoDefault = 2u;

    private readonly ConcurrentQueue<string> _queue = new();
    private readonly AutoResetEvent _ready = new(initialState: false);
    private readonly CancellationTokenSource _cts = new();
    private readonly Thread _worker;
    private DateTime _lastSpoken = DateTime.MinValue;
    private string _lastText = string.Empty;
    private volatile bool _enabled = true;

    public bool Enabled
    {
        get => _enabled;
        set => _enabled = value;
    }

    public event Action<byte[]>? PcmReady;

    public VoiceAnnouncer()
    {
        _worker = new Thread(WorkLoop)
        {
            IsBackground = true,
            Name = "BADGE voice"
        };
        _worker.Start();
    }

    public void Announce(string text)
    {
        if (string.IsNullOrWhiteSpace(text))
        {
            return;
        }
        string trimmed = text.Length > 140 ? text[..140] : text;
        if (!trimmed.Equals(_lastText, StringComparison.OrdinalIgnoreCase) ||
            !(DateTime.UtcNow - _lastSpoken < TimeSpan.FromSeconds(15.0)))
        {
            _lastText = trimmed;
            _lastSpoken = DateTime.UtcNow;
            while (_queue.TryDequeue(out _))
            {
            }
            _queue.Enqueue(trimmed);
            _ready.Set();
        }
    }

    private void WorkLoop()
    {
        using var speechSynthesizer = new SpeechSynthesizer();
        speechSynthesizer.Rate = 0;
        var formatInfo = new SpeechAudioFormatInfo(SampleRate, AudioBitsPerSample.Sixteen, AudioChannel.Mono);

        while (!_cts.IsCancellationRequested)
        {
            if (!_queue.TryDequeue(out string? text))
            {
                _ready.WaitOne(100);
                continue;
            }
            while (_queue.TryDequeue(out string? newer))
            {
                text = newer;
            }
            try
            {
                using var memoryStream = new MemoryStream();
                speechSynthesizer.SetOutputToAudioStream(memoryStream, formatInfo);
                speechSynthesizer.Speak(text);
                speechSynthesizer.SetOutputToNull();
                byte[] pcm = memoryStream.ToArray();
                PcmReady?.Invoke(pcm);
                if (Enabled)
                {
                    PlayWave(BuildWave(pcm));
                }
            }
            catch
            {
            }
        }
    }

    private static byte[] BuildWave(byte[] pcm)
    {
        using var memoryStream = new MemoryStream(44 + pcm.Length);
        using var binaryWriter = new BinaryWriter(memoryStream);
        binaryWriter.Write("RIFF"u8.ToArray());
        binaryWriter.Write(36 + pcm.Length);
        binaryWriter.Write("WAVEfmt "u8.ToArray());
        binaryWriter.Write(16);
        binaryWriter.Write((short)1);
        binaryWriter.Write((short)1);
        binaryWriter.Write(SampleRate);
        binaryWriter.Write(SampleRate * 2);
        binaryWriter.Write((short)2);
        binaryWriter.Write((short)16);
        binaryWriter.Write("data"u8.ToArray());
        binaryWriter.Write(pcm.Length);
        binaryWriter.Write(pcm);
        return memoryStream.ToArray();
    }

    public static byte[]? TrySynthesizePcm(string text)
    {
        if (string.IsNullOrWhiteSpace(text))
        {
            return null;
        }
        try
        {
            using var speechSynthesizer = new SpeechSynthesizer();
            speechSynthesizer.Rate = 0;
            var formatInfo = new SpeechAudioFormatInfo(SampleRate, AudioBitsPerSample.Sixteen, AudioChannel.Mono);
            using var memoryStream = new MemoryStream();
            speechSynthesizer.SetOutputToAudioStream(memoryStream, formatInfo);
            speechSynthesizer.Speak(text);
            speechSynthesizer.SetOutputToNull();
            byte[] pcm = memoryStream.ToArray();
            return pcm.Length > 0 ? pcm : null;
        }
        catch
        {
            return null;
        }
    }

    private static void PlayWave(byte[] wav)
    {
        GCHandle handle = GCHandle.Alloc(wav, GCHandleType.Pinned);
        try
        {
            PlaySound(handle.AddrOfPinnedObject(), IntPtr.Zero, SoundMemory | SoundNoDefault);
        }
        finally
        {
            handle.Free();
        }
    }

    [DllImport("winmm.dll", SetLastError = true)]
    private static extern bool PlaySound(nint sound, nint module, uint flags);

    public void Dispose()
    {
        _cts.Cancel();
        _ready.Set();
        try
        {
            _worker.Join(2000);
        }
        catch
        {
        }
        _ready.Dispose();
        _cts.Dispose();
    }
}
