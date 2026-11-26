using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Net;
using System.Net.Sockets;
using System.Text;
using System.Text.Json;
using System.Threading;
using System.Threading.Tasks;

namespace Pathguide;

/// <summary>
/// Built-in local LAN HTTP noise relay (port 8790) matching alerts/band_relay.py's exact
/// GET /health and POST /noise contract so Pathguide.exe can act as the single owner of
/// the ESP32-S3 band's TCP 10000 (audio) and TCP 10001 (LiDAR/motor) ports.
///
/// Uses TcpListener directly (no HttpListener URLACL/admin elevation needed on Windows).
/// Safety rule (AGENTS.md rule 1): if a local obstacle warning was active within the hold
/// window, noise alerts are dropped and any remaining multi-pulse vibration is cancelled.
/// </summary>
internal sealed class NoiseRelayServer : IDisposable
{
    public const int DefaultPort = 8790;
    public const int AudioSampleRate = 12000;
    public const double DefaultObstacleHoldSeconds = 3.0;
    public const int DefaultPulseGapMs = 200;

    private static readonly IReadOnlyDictionary<string, int[]> Patterns = new Dictionary<string, int[]>(StringComparer.OrdinalIgnoreCase)
    {
        ["crowd"] = [200, 200, 200],
        ["spike"] = [400],
    };

    private static readonly IReadOnlyDictionary<string, string> SpokenText = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase)
    {
        ["crowd"] = "Crowded area.",
        ["spike"] = "Loud noise.",
    };

    private static readonly IReadOnlyDictionary<string, double> DefaultCooldownsSec = new Dictionary<string, double>(StringComparer.OrdinalIgnoreCase)
    {
        ["crowd"] = 30.0,
        ["spike"] = 5.0,
    };

    private readonly Func<bool> _isBandConnected;
    private readonly Func<bool> _isAudioConnected;
    private readonly Func<bool> _isObstacleActive;
    private readonly Func<int, Task<bool>> _sendMotorAsync;
    private readonly Func<string, byte[], Task<bool>> _sendVoiceAsync;
    private readonly Action<NoiseAlertTriggered>? _onTriggered;
    private readonly Action<string>? _log;
    private readonly Dictionary<string, double> _cooldownsSec;
    private readonly int _pulseGapMs;
    private readonly Dictionary<string, byte[]> _clips;

    private readonly object _cooldownLock = new();
    private readonly Dictionary<string, long> _lastTriggeredTick = new(StringComparer.OrdinalIgnoreCase);

    private TcpListener? _listener;
    private CancellationTokenSource? _cts;
    private Task? _acceptTask;

    public int ListeningPort { get; private set; }
    public bool IsListening => _listener != null && _cts is { IsCancellationRequested: false };

    public NoiseRelayServer(
        Func<bool> isBandConnected,
        Func<bool> isAudioConnected,
        Func<bool> isObstacleActive,
        Func<int, Task<bool>> sendMotorAsync,
        Func<string, byte[], Task<bool>> sendVoiceAsync,
        Action<NoiseAlertTriggered>? onTriggered = null,
        Action<string>? log = null,
        IReadOnlyDictionary<string, double>? cooldownOverridesSec = null,
        int pulseGapMs = DefaultPulseGapMs,
        IReadOnlyDictionary<string, byte[]>? clips = null)
    {
        _isBandConnected = isBandConnected;
        _isAudioConnected = isAudioConnected;
        _isObstacleActive = isObstacleActive;
        _sendMotorAsync = sendMotorAsync;
        _sendVoiceAsync = sendVoiceAsync;
        _onTriggered = onTriggered;
        _log = log;
        _pulseGapMs = Math.Max(0, pulseGapMs);
        _cooldownsSec = new Dictionary<string, double>(DefaultCooldownsSec, StringComparer.OrdinalIgnoreCase);
        if (cooldownOverridesSec != null)
        {
            foreach (KeyValuePair<string, double> pair in cooldownOverridesSec)
                _cooldownsSec[pair.Key] = pair.Value;
        }
        _clips = new Dictionary<string, byte[]>(StringComparer.OrdinalIgnoreCase);
        foreach (string kind in Patterns.Keys)
        {
            if (clips != null && clips.TryGetValue(kind, out byte[]? custom) && custom.Length > 0)
                _clips[kind] = custom;
            else
                _clips[kind] = BuildFallbackTonePcm();
        }
    }

    public bool Start(int port = DefaultPort, IPAddress? bindAddress = null)
    {
        Stop();
        var cts = new CancellationTokenSource();
        var listener = new TcpListener(bindAddress ?? IPAddress.Any, port);
        try
        {
            listener.Start();
            ListeningPort = ((IPEndPoint)listener.LocalEndpoint).Port;
            _listener = listener;
            _cts = cts;
            _acceptTask = Task.Run(() => AcceptLoopAsync(listener, cts.Token), cts.Token);
            _log?.Invoke($"Phone noise relay listening on port {ListeningPort} (single ESP32 band owner).");
            return true;
        }
        catch (SocketException ex)
        {
            listener.Stop();
            cts.Dispose();
            _log?.Invoke($"Phone noise relay skipped on port {port} ({ex.SocketErrorCode}); another relay may already be running.");
            return false;
        }
        catch (Exception ex)
        {
            listener.Stop();
            cts.Dispose();
            _log?.Invoke($"Phone noise relay could not start on port {port}: {ex.Message}");
            return false;
        }
    }

    public void Stop()
    {
        CancellationTokenSource? cts = Interlocked.Exchange(ref _cts, null);
        TcpListener? listener = Interlocked.Exchange(ref _listener, null);
        try { cts?.Cancel(); } catch { }
        try { listener?.Stop(); } catch { }
        cts?.Dispose();
        ListeningPort = 0;
    }

    public async Task<NoiseTriggerResult> TriggerAsync(string kind, CancellationToken cancellationToken = default)
    {
        if (string.IsNullOrWhiteSpace(kind) || !Patterns.TryGetValue(kind.Trim(), out int[]? pulses))
            throw new ArgumentException($"unknown kind '{kind}'; use one of crowd, spike");

        string normalized = kind.Trim().ToLowerInvariant();
        long startTick = Stopwatch.GetTimestamp();

        if (!_isBandConnected())
            return NoiseTriggerResult.NotSent("band not connected");

        if (_isObstacleActive())
        {
            _log?.Invoke($"Phone noise ({normalized}) dropped: local obstacle warning takes priority.");
            return NoiseTriggerResult.NotSent("obstacle");
        }

        double cooldownSec = _cooldownsSec.GetValueOrDefault(normalized, 5.0);
        lock (_cooldownLock)
        {
            if (_lastTriggeredTick.TryGetValue(normalized, out long lastTick))
            {
                double elapsedSec = Stopwatch.GetElapsedTime(lastTick).TotalSeconds;
                double wait = cooldownSec - elapsedSec;
                if (wait > 0)
                    return NoiseTriggerResult.Cooldown(Math.Round(wait, 1));
            }
            _lastTriggeredTick[normalized] = startTick;
        }

        var firstMotorReady = new TaskCompletionSource<double?>(TaskCreationOptions.RunContinuationsAsynchronously);
        var voiceReady = new TaskCompletionSource<(bool Ok, double? Ms)>(TaskCreationOptions.RunContinuationsAsynchronously);

        _ = Task.Run(async () =>
        {
            try
            {
                for (int i = 0; i < pulses.Length; i++)
                {
                    if (cancellationToken.IsCancellationRequested) return;
                    if (i > 0 && _isObstacleActive())
                    {
                        _log?.Invoke($"Phone noise ({normalized}) remaining vibration cancelled: local obstacle warning active.");
                        return;
                    }
                    bool ok = false;
                    try { ok = await _sendMotorAsync(pulses[i]).ConfigureAwait(false); }
                    catch { ok = false; }
                    if (i == 0)
                        firstMotorReady.TrySetResult(ok ? Math.Round(Stopwatch.GetElapsedTime(startTick).TotalMilliseconds, 1) : null);
                    if (!ok) return;
                    if (i < pulses.Length - 1)
                        await Task.Delay(pulses[i] + _pulseGapMs, cancellationToken).ConfigureAwait(false);
                }
            }
            catch (OperationCanceledException)
            {
                firstMotorReady.TrySetResult(null);
            }
            catch
            {
                firstMotorReady.TrySetResult(null);
            }
        }, CancellationToken.None);

        _ = Task.Run(async () =>
        {
            try
            {
                string spoken = SpokenText[normalized];
                byte[] pcm = _clips[normalized];
                bool ok = await _sendVoiceAsync(spoken, pcm).ConfigureAwait(false);
                double? ms = ok ? Math.Round(Stopwatch.GetElapsedTime(startTick).TotalMilliseconds, 1) : null;
                voiceReady.TrySetResult((ok, ms));
            }
            catch
            {
                voiceReady.TrySetResult((false, null));
            }
        }, CancellationToken.None);

        Task motorWait = Task.WhenAny(firstMotorReady.Task, Task.Delay(2000, CancellationToken.None));
        Task voiceWait = Task.WhenAny(voiceReady.Task, Task.Delay(2000, CancellationToken.None));
        await Task.WhenAll(motorWait, voiceWait).ConfigureAwait(false);

        double? motorMs = firstMotorReady.Task.IsCompletedSuccessfully ? firstMotorReady.Task.Result : null;
        (bool voiceOk, double? voiceMs) = voiceReady.Task.IsCompletedSuccessfully ? voiceReady.Task.Result : (false, null);
        long serverDurationMs = (long)Stopwatch.GetElapsedTime(startTick).TotalMilliseconds;

        var triggered = new NoiseAlertTriggered(
            Kind: normalized,
            SpokenText: SpokenText[normalized],
            MotorMs: motorMs,
            VoiceSent: voiceOk,
            VoiceMs: voiceMs,
            ServerDurationMs: serverDurationMs,
            PatternPulsesMs: pulses);

        try { _onTriggered?.Invoke(triggered); } catch { }

        return new NoiseTriggerResult(
            Sent: true,
            Kind: normalized,
            Reason: null,
            WaitSec: null,
            MotorMs: motorMs,
            Voice: voiceOk,
            VoiceMs: voiceMs);
    }

    private async Task AcceptLoopAsync(TcpListener listener, CancellationToken token)
    {
        while (!token.IsCancellationRequested)
        {
            TcpClient client;
            try
            {
                client = await listener.AcceptTcpClientAsync(token).ConfigureAwait(false);
            }
            catch (OperationCanceledException)
            {
                break;
            }
            catch (ObjectDisposedException)
            {
                break;
            }
            catch (SocketException)
            {
                if (token.IsCancellationRequested) break;
                continue;
            }

            _ = HandleClientAsync(client, token);
        }
    }

    private async Task HandleClientAsync(TcpClient client, CancellationToken token)
    {
        using (client)
        {
            client.ReceiveTimeout = 2000;
            client.SendTimeout = 2000;
            try
            {
                using NetworkStream stream = client.GetStream();
                HttpRequest? req = await ReadHttpRequestAsync(stream, token).ConfigureAwait(false);
                if (req == null) return;

                if (req.Method == "GET" && req.Path == "/health")
                {
                    string json = JsonSerializer.Serialize(new
                    {
                        band = _isBandConnected(),
                        audio = _isAudioConnected(),
                        owner = "pathguide-desktop",
                    });
                    await WriteJsonResponseAsync(stream, 200, "OK", json, token).ConfigureAwait(false);
                    return;
                }

                if (req.Method == "POST" && req.Path == "/noise")
                {
                    if (req.Body.Length == 0 || req.Body.Length > 4096)
                    {
                        await WriteJsonResponseAsync(stream, 400, "Bad Request",
                            JsonSerializer.Serialize(new { error = "body missing or too large" }), token).ConfigureAwait(false);
                        return;
                    }

                    string? kind;
                    try
                    {
                        using JsonDocument doc = JsonDocument.Parse(req.Body);
                        if (doc.RootElement.ValueKind != JsonValueKind.Object ||
                            !doc.RootElement.TryGetProperty("kind", out JsonElement kindEl) ||
                            kindEl.ValueKind != JsonValueKind.String)
                        {
                            await WriteJsonResponseAsync(stream, 400, "Bad Request",
                                JsonSerializer.Serialize(new { error = "kind must be text" }), token).ConfigureAwait(false);
                            return;
                        }
                        kind = kindEl.GetString();
                    }
                    catch (JsonException ex)
                    {
                        await WriteJsonResponseAsync(stream, 400, "Bad Request",
                            JsonSerializer.Serialize(new { error = ex.Message }), token).ConfigureAwait(false);
                        return;
                    }

                    try
                    {
                        NoiseTriggerResult result = await TriggerAsync(kind ?? string.Empty, token).ConfigureAwait(false);
                        await WriteJsonResponseAsync(stream, 200, "OK", result.ToJson(), token).ConfigureAwait(false);
                    }
                    catch (ArgumentException ex)
                    {
                        await WriteJsonResponseAsync(stream, 400, "Bad Request",
                            JsonSerializer.Serialize(new { error = ex.Message }), token).ConfigureAwait(false);
                    }
                    return;
                }

                await WriteJsonResponseAsync(stream, 404, "Not Found",
                    JsonSerializer.Serialize(new { error = "not found" }), token).ConfigureAwait(false);
            }
            catch
            {
                // Ignore malformed or abruptly closed client sockets.
            }
        }
    }

    private static async Task<HttpRequest?> ReadHttpRequestAsync(NetworkStream stream, CancellationToken token)
    {
        const int maxHeaderBytes = 8192;
        byte[] buf = new byte[maxHeaderBytes];
        int total = 0;
        int headerEnd = -1;

        while (total < maxHeaderBytes)
        {
            int read = await stream.ReadAsync(buf.AsMemory(total, maxHeaderBytes - total), token).ConfigureAwait(false);
            if (read <= 0) return null;
            total += read;
            headerEnd = FindHeaderEnd(buf, total);
            if (headerEnd >= 0) break;
        }
        if (headerEnd < 0) return null;

        string headerText = Encoding.ASCII.GetString(buf, 0, headerEnd);
        string[] lines = headerText.Split(["\r\n"], StringSplitOptions.None);
        if (lines.Length == 0) return null;

        string[] requestLine = lines[0].Split(' ', StringSplitOptions.RemoveEmptyEntries);
        if (requestLine.Length < 2) return null;

        string method = requestLine[0].ToUpperInvariant();
        string path = requestLine[1];
        int queryIdx = path.IndexOf('?');
        if (queryIdx >= 0) path = path[..queryIdx];

        int contentLength = 0;
        for (int i = 1; i < lines.Length; i++)
        {
            int colon = lines[i].IndexOf(':');
            if (colon <= 0) continue;
            string name = lines[i][..colon].Trim();
            if (name.Equals("Content-Length", StringComparison.OrdinalIgnoreCase))
            {
                int.TryParse(lines[i][(colon + 1)..].Trim(), out contentLength);
                break;
            }
        }

        if (contentLength < 0 || contentLength > 4096)
            return new HttpRequest(method, path, Array.Empty<byte>());

        int bodyOffset = headerEnd + 4;
        int alreadyHave = Math.Min(contentLength, Math.Max(0, total - bodyOffset));
        byte[] body = new byte[contentLength];
        if (alreadyHave > 0)
            Buffer.BlockCopy(buf, bodyOffset, body, 0, alreadyHave);

        int received = alreadyHave;
        while (received < contentLength)
        {
            int read = await stream.ReadAsync(body.AsMemory(received, contentLength - received), token).ConfigureAwait(false);
            if (read <= 0) break;
            received += read;
        }

        if (received < contentLength)
            Array.Resize(ref body, received);

        return new HttpRequest(method, path, body);
    }

    private static int FindHeaderEnd(byte[] buf, int length)
    {
        for (int i = 0; i <= length - 4; i++)
        {
            if (buf[i] == '\r' && buf[i + 1] == '\n' && buf[i + 2] == '\r' && buf[i + 3] == '\n')
                return i;
        }
        return -1;
    }

    private static async Task WriteJsonResponseAsync(
        NetworkStream stream,
        int statusCode,
        string reasonPhrase,
        string jsonBody,
        CancellationToken token)
    {
        byte[] payload = Encoding.UTF8.GetBytes(jsonBody);
        string header =
            $"HTTP/1.1 {statusCode} {reasonPhrase}\r\n" +
            "Content-Type: application/json\r\n" +
            $"Content-Length: {payload.Length}\r\n" +
            "Connection: close\r\n\r\n";
        byte[] headerBytes = Encoding.ASCII.GetBytes(header);
        await stream.WriteAsync(headerBytes, token).ConfigureAwait(false);
        await stream.WriteAsync(payload, token).ConfigureAwait(false);
        await stream.FlushAsync(token).ConfigureAwait(false);
    }

    /// <summary>
    /// Short two-tone chime (12 kHz mono 16-bit LE PCM) matching alerts/band_relay.py's fallback tone.
    /// </summary>
    public static byte[] BuildFallbackTonePcm()
    {
        using var ms = new MemoryStream();
        using var bw = new BinaryWriter(ms);
        foreach ((double freq, double seconds) in new[] { (880.0, 0.18), (660.0, 0.22) })
        {
            int totalSamples = (int)(AudioSampleRate * seconds);
            for (int i = 0; i < totalSamples; i++)
            {
                double fade = Math.Min(1.0, Math.Min(i / 120.0, (totalSamples - i) / 120.0));
                short sample = (short)(12000.0 * fade * Math.Sin(2.0 * Math.PI * freq * i / AudioSampleRate));
                bw.Write(sample);
            }
        }
        return ms.ToArray();
    }

    public void Dispose() => Stop();

    private sealed record HttpRequest(string Method, string Path, byte[] Body);
}

internal sealed record NoiseAlertTriggered(
    string Kind,
    string SpokenText,
    double? MotorMs,
    bool VoiceSent,
    double? VoiceMs,
    long ServerDurationMs,
    int[] PatternPulsesMs);

internal sealed record NoiseTriggerResult(
    bool Sent,
    string? Kind,
    string? Reason,
    double? WaitSec,
    double? MotorMs,
    bool Voice,
    double? VoiceMs)
{
    public static NoiseTriggerResult NotSent(string reason) =>
        new(false, null, reason, null, null, false, null);

    public static NoiseTriggerResult Cooldown(double waitSec) =>
        new(false, null, "cooldown", waitSec, null, false, null);

    public string ToJson()
    {
        if (!Sent)
        {
            if (WaitSec is double w)
                return JsonSerializer.Serialize(new { sent = false, reason = Reason, wait_sec = w });
            return JsonSerializer.Serialize(new { sent = false, reason = Reason });
        }

        return JsonSerializer.Serialize(new
        {
            sent = true,
            kind = Kind,
            motor_ms = MotorMs,
            voice = Voice,
            voice_ms = VoiceMs,
        });
    }
}
