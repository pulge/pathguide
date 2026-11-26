using System;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Net;
using System.Net.Sockets;
using System.Text;
using System.Threading;
using System.Threading.Tasks;

namespace BADGEv3.Streaming;

internal readonly record struct StoplightReading(
    string State,
    bool IsPresent,
    int Rssi,
    uint AgeMilliseconds,
    ushort RemainingSeconds,
    bool IsAutomatic);

internal sealed class StoplightWifiClient : IDisposable
{
    public const int DefaultPort = 10002;
    private const int DiscoveryPort = 8888;
    private const string DiscoveryMagic = "PATHGUIDE_STOPLIGHT_DISCOVER";
    private const string DiscoveryPrefix = "PATHGUIDE_STOPLIGHT_HERE";

    private TcpClient? _client;
    private CancellationTokenSource? _cts;

    public bool IsConnected => _client?.Connected ?? false;

    public event Action<StoplightReading>? ReadingReceived;

    public event Action<string>? StatusChanged;

    public async Task ConnectAsync(string address, int port, CancellationToken cancellationToken = default)
    {
        Disconnect();
        _cts = CancellationTokenSource.CreateLinkedTokenSource(cancellationToken);
        string host = IPAddress.TryParse(address, out _)
            ? address
            : await ResolveHostByMacAsync(address, _cts.Token).ConfigureAwait(false);
        await ConnectSocketAsync(host, port, _cts.Token).ConfigureAwait(false);
        StatusChanged?.Invoke($"Stoplight connected to {host}:{port}");
        _ = ReceiveLoopAsync(host, port, _cts.Token);
    }

    private async Task<string> ResolveHostByMacAsync(string macAddress, CancellationToken token)
    {
        string target = NormalizeMac(macAddress);
        if (target.Length != 12)
        {
            throw new ArgumentException("The stoplight MAC address must contain 12 hexadecimal digits.");
        }

        StatusChanged?.Invoke("Searching for stoplight " + macAddress + "...");
        using var timeout = CancellationTokenSource.CreateLinkedTokenSource(token);
        timeout.CancelAfter(TimeSpan.FromSeconds(6.0));
        using var udp = new UdpClient { EnableBroadcast = true };
        byte[] request = Encoding.ASCII.GetBytes(DiscoveryMagic);
        Task sender = BroadcastPingsAsync(udp, request, timeout.Token);
        try
        {
            while (!timeout.IsCancellationRequested)
            {
                UdpReceiveResult reply = await udp.ReceiveAsync(timeout.Token).ConfigureAwait(false);
                string text = Encoding.ASCII.GetString(reply.Buffer);
                if (text.StartsWith(DiscoveryPrefix, StringComparison.Ordinal))
                {
                    string[] parts = text.Split(' ', StringSplitOptions.RemoveEmptyEntries);
                    if (parts.Length >= 3 && NormalizeMac(parts[1]) == target)
                    {
                        int sep = parts[2].LastIndexOf(':');
                        return sep > 0 ? parts[2][..sep] : parts[2];
                    }
                }
            }
        }
        catch (OperationCanceledException) when (!token.IsCancellationRequested)
        {
            throw new TimeoutException("No Wi-Fi stoplight with MAC " + macAddress + " answered.");
        }
        finally
        {
            timeout.Cancel();
            udp.Close();
            try
            {
                await sender.ConfigureAwait(false);
            }
            catch
            {
            }
        }
        throw new TimeoutException("No Wi-Fi stoplight with MAC " + macAddress + " answered.");
    }

    private static async Task BroadcastPingsAsync(UdpClient udp, byte[] request, CancellationToken token)
    {
        var destination = new IPEndPoint(IPAddress.Broadcast, DiscoveryPort);
        while (!token.IsCancellationRequested)
        {
            await udp.SendAsync(request, destination, token).ConfigureAwait(false);
            await Task.Delay(500, token).ConfigureAwait(false);
        }
    }

    private async Task ConnectSocketAsync(string host, int port, CancellationToken token)
    {
        CloseSocket();
        var client = new TcpClient { NoDelay = true };
        try
        {
            StatusChanged?.Invoke($"Connecting to stoplight {host}:{port}...");
            await client.ConnectAsync(host, port, token).ConfigureAwait(false);
            _client = client;
        }
        catch
        {
            client.Dispose();
            throw;
        }
    }

    private async Task ReceiveLoopAsync(string host, int port, CancellationToken token)
    {
        while (!token.IsCancellationRequested)
        {
            try
            {
                NetworkStream stream = _client?.GetStream() ?? throw new IOException("Stoplight socket unavailable.");
                using var reader = new StreamReader(stream, null, detectEncodingFromByteOrderMarks: true, -1, leaveOpen: true);
                while (!token.IsCancellationRequested)
                {
                    string? line = await reader.ReadLineAsync(token).AsTask().WaitAsync(TimeSpan.FromSeconds(2.0), token).ConfigureAwait(false);
                    if (line == null)
                    {
                        throw new IOException("Stoplight connection closed.");
                    }
                    string[] fields = line.Split(',');
                    if (fields.Length == 4 &&
                        fields[0] == "LIGHT" &&
                        ushort.TryParse(fields[2], CultureInfo.InvariantCulture, out ushort seconds))
                    {
                        string state = fields[1] switch
                        {
                            "R" => "RED",
                            "Y" => "YELLOW",
                            "G" => "GREEN",
                            "O" => "OFF",
                            _ => "ABSENT"
                        };
                        ReadingReceived?.Invoke(new StoplightReading(state, state != "ABSENT", 0, 0u, seconds, fields[3] == "A"));
                    }
                }
            }
            catch (OperationCanceledException)
            {
                break;
            }
            catch
            {
                ReadingReceived?.Invoke(new StoplightReading("ABSENT", IsPresent: false, 0, 0u, 0, IsAutomatic: false));
                StatusChanged?.Invoke("No stoplight connection; reconnecting...");
            }

            CloseSocket();
            if (token.IsCancellationRequested)
            {
                break;
            }

            try
            {
                await Task.Delay(2000, token).ConfigureAwait(false);
                await ConnectSocketAsync(host, port, token).ConfigureAwait(false);
                StatusChanged?.Invoke("Stoplight reconnected");
            }
            catch (OperationCanceledException)
            {
                break;
            }
            catch
            {
                StatusChanged?.Invoke("Waiting for Wi-Fi stoplight...");
            }
        }
        CloseSocket();
    }

    private static string NormalizeMac(string value) =>
        new(value.Where(Uri.IsHexDigit).Select(char.ToUpperInvariant).ToArray());

    private void CloseSocket()
    {
        _client?.Dispose();
        _client = null;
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
        CloseSocket();
        _cts?.Dispose();
        _cts = null;
    }

    public void Dispose()
    {
        Disconnect();
    }
}
