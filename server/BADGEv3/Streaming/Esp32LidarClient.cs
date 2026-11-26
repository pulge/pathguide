using System;
using System.Globalization;
using System.IO;
using System.Net.Sockets;
using System.Text;
using System.Threading;
using System.Threading.Tasks;

namespace BADGEv3.Streaming;

internal readonly record struct LidarReading(ushort DistanceCm, ushort Strength, float TemperatureC, bool IsValid);

internal sealed class Esp32LidarClient : IDisposable
{
    public const int LidarPort = 10001;

    private TcpClient? _client;
    private CancellationTokenSource? _cts;
    private readonly SemaphoreSlim _writeLock = new(1, 1);
    private volatile bool _desiredFlashlight;

    public bool IsConnected => _client?.Connected ?? false;

    public event Action<LidarReading>? ReadingReceived;

    public event Action<bool>? FlashlightStateReceived;

    public event Action<bool>? MotorStateReceived;

    public event Action<ushort>? LocalObstacleReceived;

    public event Action<string>? StatusChanged;

    public async Task ConnectAsync(string host, CancellationToken cancellationToken = default)
    {
        Disconnect();
        _cts = CancellationTokenSource.CreateLinkedTokenSource(cancellationToken);
        StatusChanged?.Invoke($"LiDAR: connecting to {host}:{LidarPort}...");
        await ConnectSocketAsync(host, _cts.Token).ConfigureAwait(false);
        await SendFlashlightAsync(_desiredFlashlight, _cts.Token).ConfigureAwait(false);
        StatusChanged?.Invoke("LiDAR: connected");
        _ = ReceiveLoopAsync(host, _cts.Token);
    }

    private async Task ConnectSocketAsync(string host, CancellationToken token)
    {
        CloseSocket();
        var client = new TcpClient { NoDelay = true };
        try
        {
            await client.ConnectAsync(host, LidarPort, token).ConfigureAwait(false);
            _client = client;
        }
        catch
        {
            client.Dispose();
            throw;
        }
    }

    private async Task ReceiveLoopAsync(string host, CancellationToken token)
    {
        while (!token.IsCancellationRequested)
        {
            try
            {
                NetworkStream stream = _client?.GetStream() ?? throw new IOException("Telemetry socket is unavailable.");
                using var reader = new StreamReader(stream, null, detectEncodingFromByteOrderMarks: true, -1, leaveOpen: true);
                while (!token.IsCancellationRequested)
                {
                    string? line = await reader.ReadLineAsync(token).ConfigureAwait(false);
                    if (line == null)
                    {
                        throw new IOException("Telemetry connection closed.");
                    }
                    string[] fields = line.Split(',');
                    if (fields.Length == 5 &&
                        fields[0] == "LIDAR" &&
                        ushort.TryParse(fields[1], CultureInfo.InvariantCulture, out ushort distance) &&
                        ushort.TryParse(fields[2], CultureInfo.InvariantCulture, out ushort strength) &&
                        float.TryParse(fields[3], CultureInfo.InvariantCulture, out float temperature) &&
                        int.TryParse(fields[4], CultureInfo.InvariantCulture, out int valid))
                    {
                        ReadingReceived?.Invoke(new LidarReading(distance, strength, temperature, valid == 1));
                    }
                    else if (fields.Length == 2 && fields[0] == "FLASH" && int.TryParse(fields[1], out int flashlight))
                    {
                        FlashlightStateReceived?.Invoke(flashlight == 1);
                    }
                    else if (fields.Length == 2 && fields[0] == "MOTOR" && int.TryParse(fields[1], out int motor))
                    {
                        MotorStateReceived?.Invoke(motor == 1);
                    }
                    else if (fields.Length >= 2 && fields[0] == "LOCAL" && fields[1] == "OBSTACLE")
                    {
                        ushort obstacleCm = fields.Length >= 3 && ushort.TryParse(fields[2], CultureInfo.InvariantCulture, out ushort parsedCm)
                            ? parsedCm
                            : (ushort)0;
                        LocalObstacleReceived?.Invoke(obstacleCm);
                    }
                }
            }
            catch (OperationCanceledException)
            {
                break;
            }
            catch (Exception)
            {
                StatusChanged?.Invoke("LiDAR: reconnecting...");
            }

            CloseSocket();
            if (token.IsCancellationRequested)
            {
                break;
            }

            try
            {
                await Task.Delay(2000, token).ConfigureAwait(false);
                await ConnectSocketAsync(host, token).ConfigureAwait(false);
                await SendFlashlightAsync(_desiredFlashlight, token).ConfigureAwait(false);
                StatusChanged?.Invoke("LiDAR: connected");
            }
            catch (OperationCanceledException)
            {
                break;
            }
            catch (Exception)
            {
                StatusChanged?.Invoke("LiDAR: waiting to reconnect...");
            }
        }
        CloseSocket();
    }

    public async Task SetFlashlightAsync(bool enabled)
    {
        _desiredFlashlight = enabled;
        CancellationTokenSource? cts = _cts;
        TcpClient? client = _client;
        if (client != null && client.Connected && cts != null)
        {
            await SendFlashlightAsync(enabled, cts.Token).ConfigureAwait(false);
        }
    }

    private async Task SendFlashlightAsync(bool enabled, CancellationToken token)
    {
        await _writeLock.WaitAsync(token).ConfigureAwait(false);
        try
        {
            NetworkStream? stream = _client?.GetStream();
            if (stream != null)
            {
                byte[] command = Encoding.ASCII.GetBytes(enabled ? "FLASH,1\n" : "FLASH,0\n");
                await stream.WriteAsync(command, token).ConfigureAwait(false);
                await stream.FlushAsync(token).ConfigureAwait(false);
            }
        }
        finally
        {
            _writeLock.Release();
        }
    }

    public async Task PulseMotorAsync(int milliseconds)
    {
        CancellationTokenSource? cts = _cts;
        TcpClient? client = _client;
        if (client == null || !client.Connected || cts == null)
        {
            return;
        }
        int duration = Math.Clamp(milliseconds, 50, 2000);
        await _writeLock.WaitAsync(cts.Token).ConfigureAwait(false);
        try
        {
            NetworkStream? stream = _client?.GetStream();
            if (stream != null)
            {
                byte[] command = Encoding.ASCII.GetBytes($"MOTOR,{duration}\n");
                await stream.WriteAsync(command, cts.Token).ConfigureAwait(false);
                await stream.FlushAsync(cts.Token).ConfigureAwait(false);
            }
        }
        finally
        {
            _writeLock.Release();
        }
    }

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
        _writeLock.Dispose();
    }
}
