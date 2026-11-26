using System;
using System.Buffers.Binary;
using System.Net.Sockets;
using System.Text;
using System.Threading;
using System.Threading.Tasks;

namespace BADGEv3.Streaming;

internal sealed class Esp32AudioClient : IDisposable
{
    public const int AudioPort = 10000;
    private static readonly byte[] Handshake = Encoding.ASCII.GetBytes("BADGE_AUDIO_V1\n");

    private readonly SemaphoreSlim _sendLock = new(1, 1);
    private TcpClient? _client;
    private NetworkStream? _stream;
    private CancellationTokenSource? _cts;
    private int _latestSendGeneration;

    public bool IsConnected => _client is { Connected: true } && _stream != null;

    public int VolumePercent { get; set; } = 160;

    public event Action<string>? StatusChanged;

    public async Task ConnectAsync(string host, CancellationToken cancellationToken = default)
    {
        Disconnect();
        _cts = CancellationTokenSource.CreateLinkedTokenSource(cancellationToken);
        _client = new TcpClient { NoDelay = true };
        StatusChanged?.Invoke($"Audio: connecting to {host}:{AudioPort}...");
        await _client.ConnectAsync(host, AudioPort, _cts.Token).ConfigureAwait(false);
        _stream = _client.GetStream();
        await _stream.WriteAsync(Handshake, _cts.Token).ConfigureAwait(false);
        await _stream.FlushAsync(_cts.Token).ConfigureAwait(false);
        StatusChanged?.Invoke("Audio: connected");
    }

    public async Task SendPcmAsync(byte[] pcm)
    {
        if (pcm.Length == 0 || !IsConnected)
        {
            return;
        }
        int generation = Interlocked.Increment(ref _latestSendGeneration);
        await _sendLock.WaitAsync().ConfigureAwait(false);
        try
        {
            if (generation == Volatile.Read(ref _latestSendGeneration))
            {
                NetworkStream? stream = _stream;
                CancellationTokenSource? cts = _cts;
                if (stream != null && cts != null && !cts.IsCancellationRequested)
                {
                    byte[] output = ApplyVolume(pcm, VolumePercent);
                    byte[] header = new byte[4];
                    BinaryPrimitives.WriteInt32BigEndian(header, output.Length);
                    await stream.WriteAsync(header, cts.Token).ConfigureAwait(false);
                    await stream.WriteAsync(output, cts.Token).ConfigureAwait(false);
                    await stream.FlushAsync(cts.Token).ConfigureAwait(false);
                }
            }
        }
        catch (OperationCanceledException)
        {
        }
        catch (Exception ex)
        {
            StatusChanged?.Invoke("Audio error: " + ex.Message);
            Disconnect();
        }
        finally
        {
            _sendLock.Release();
        }
    }

    private static byte[] ApplyVolume(byte[] pcm, int volumePercent)
    {
        int clamped = Math.Clamp(volumePercent, 0, 200);
        if (clamped == 100)
        {
            return pcm;
        }
        byte[] output = new byte[pcm.Length];
        for (int i = 0; i + 1 < pcm.Length; i += 2)
        {
            short sample = BinaryPrimitives.ReadInt16LittleEndian(pcm.AsSpan(i, 2));
            int scaled = sample * clamped / 100;
            BinaryPrimitives.WriteInt16LittleEndian(output.AsSpan(i, 2), (short)Math.Clamp(scaled, -32768, 32767));
        }
        return output;
    }

    public void Disconnect()
    {
        Interlocked.Increment(ref _latestSendGeneration);
        try
        {
            _cts?.Cancel();
        }
        catch
        {
        }
        _stream?.Dispose();
        _client?.Dispose();
        _stream = null;
        _client = null;
        _cts?.Dispose();
        _cts = null;
    }

    public void Dispose()
    {
        Disconnect();
    }
}
