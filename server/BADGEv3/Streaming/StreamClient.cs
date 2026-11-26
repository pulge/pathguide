using System;
using System.Linq;
using System.Net;
using System.Net.Sockets;
using System.Text;
using System.Threading;
using System.Threading.Tasks;

namespace BADGEv3.Streaming;

internal sealed class StreamClient : IDisposable
{
    private const string Handshake = "BADGEBETA_START\n";
    private const string DiscoveryMagic = "BADGEBETA_DISCOVER";
    private const string DiscoveryPrefix = "BADGEBETA_HERE";
    private const int DiscoveryPort = 8888;

    private TcpClient? _client;
    private NetworkStream? _stream;
    private CancellationTokenSource? _cts;

    public bool IsConnected => _client?.Connected ?? false;

    public string? ConnectedHost { get; private set; }

    public event Action<byte[]>? FrameReceived;

    public event Action<string>? StatusChanged;

    public async Task ConnectByMacAsync(string macAddress, int streamPort, int timeoutSeconds = 6)
    {
        string targetMac = NormalizeMac(macAddress);
        if (targetMac.Length != 12)
        {
            throw new ArgumentException("A MAC address must be 12 hex digits.");
        }
        string host = await ResolveHostByMacAsync(macAddress, timeoutSeconds, StatusChanged);
        await ConnectAsync(host, streamPort);
    }

    internal static async Task<string> ResolveHostByMacAsync(
        string macAddress,
        int timeoutSeconds = 6,
        Action<string>? statusChanged = null)
    {
        string targetMac = NormalizeMac(macAddress);
        if (targetMac.Length != 12)
        {
            throw new ArgumentException("A MAC address must be 12 hex digits.");
        }

        statusChanged?.Invoke("Searching for " + macAddress + "...");
        string? host = null;
        using var udp = new UdpClient { EnableBroadcast = true };
        using var searchCts = new CancellationTokenSource(TimeSpan.FromSeconds(timeoutSeconds));
        byte[] magic = Encoding.ASCII.GetBytes(DiscoveryMagic);
        Task pingTask = BroadcastPingsAsync(udp, magic, searchCts.Token);
        try
        {
            while (host == null && !searchCts.IsCancellationRequested)
            {
                UdpReceiveResult reply = await udp.ReceiveAsync(searchCts.Token);
                string text = Encoding.ASCII.GetString(reply.Buffer);
                if (text.StartsWith(DiscoveryPrefix, StringComparison.Ordinal))
                {
                    string[] parts = text.Split(' ', StringSplitOptions.RemoveEmptyEntries);
                    if (parts.Length >= 3 && NormalizeMac(parts[1]) == targetMac)
                    {
                        int sep = parts[2].LastIndexOf(':');
                        host = sep >= 0 ? parts[2][..sep] : parts[2];
                    }
                }
            }
        }
        catch (OperationCanceledException)
        {
        }
        finally
        {
            searchCts.Cancel();
            udp.Close();
            try
            {
                await pingTask;
            }
            catch
            {
            }
        }

        if (host == null)
        {
            throw new TimeoutException("No ESP32 with MAC " + macAddress + " answered.");
        }
        return host;
    }

    public async Task ConnectAsync(string host, int port)
    {
        Disconnect();
        _cts = new CancellationTokenSource();
        _client = new TcpClient
        {
            NoDelay = true,
            ReceiveBufferSize = 262144
        };
        StatusChanged?.Invoke($"Connecting to {host}:{port}...");
        await _client.ConnectAsync(host, port, _cts.Token);
        _stream = _client.GetStream();
        ConnectedHost = host;
        byte[] handshake = Encoding.ASCII.GetBytes(Handshake);
        await _stream.WriteAsync(handshake, _cts.Token);
        await _stream.FlushAsync(_cts.Token);
        StatusChanged?.Invoke($"Connected to {host}:{port}");
        _ = ReceiveLoopAsync(_cts.Token);
    }

    private async Task ReceiveLoopAsync(CancellationToken token)
    {
        byte[] lengthBytes = new byte[4];
        try
        {
            while (!token.IsCancellationRequested && _stream != null && await ReadExactAsync(lengthBytes, token))
            {
                int length = (lengthBytes[0] << 24) | (lengthBytes[1] << 16) | (lengthBytes[2] << 8) | lengthBytes[3];
                if (length <= 0 || length > 10485760)
                {
                    break;
                }
                byte[] frame = new byte[length];
                if (!await ReadExactAsync(frame, token))
                {
                    break;
                }
                if (!IsCompleteJpeg(frame))
                {
                    StatusChanged?.Invoke($"Discarded corrupt JPEG ({length} bytes)");
                }
                else
                {
                    FrameReceived?.Invoke(frame);
                }
            }
        }
        catch (OperationCanceledException)
        {
        }
        catch (Exception ex)
        {
            StatusChanged?.Invoke("Error: " + ex.Message);
        }
        finally
        {
            Disconnect();
        }
    }

    private async Task<bool> ReadExactAsync(byte[] buffer, CancellationToken token)
    {
        if (_stream == null)
        {
            return false;
        }
        int offset = 0;
        while (offset < buffer.Length)
        {
            int read = await _stream.ReadAsync(buffer.AsMemory(offset), token);
            if (read == 0)
            {
                return false;
            }
            offset += read;
        }
        return true;
    }

    private static async Task BroadcastPingsAsync(UdpClient udp, byte[] data, CancellationToken token)
    {
        var destination = new IPEndPoint(IPAddress.Broadcast, DiscoveryPort);
        while (!token.IsCancellationRequested)
        {
            await udp.SendAsync(data, destination, token);
            await Task.Delay(500, token);
        }
    }

    private static string NormalizeMac(string value) =>
        new(value.Where(Uri.IsHexDigit).Select(char.ToUpperInvariant).ToArray());

    private static bool IsCompleteJpeg(byte[] frame)
    {
        if (frame.Length < 4 || frame[0] != 0xFF || frame[1] != 0xD8)
        {
            return false;
        }
        for (int i = frame.Length - 1; i > Math.Max(1, frame.Length - 64); i--)
        {
            if (frame[i - 1] == 0xFF && frame[i] == 0xD9)
            {
                return true;
            }
        }
        return false;
    }

    public void Disconnect()
    {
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
        ConnectedHost = null;
        _cts?.Dispose();
        _cts = null;
        StatusChanged?.Invoke("Disconnected");
    }

    public void Dispose()
    {
        Disconnect();
    }
}
