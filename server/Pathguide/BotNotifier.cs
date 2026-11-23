using System.Text;
using System.Text.Json;

namespace Pathguide;

/// <summary>
/// Sends device events from this desktop app to the PathGuide alert bot, which feeds the caregiver
/// Telegram alerts and the guardian app (docs/PROTOCOL.md sections 5 and 6.1, docs/INTEGRATION.md).
///
/// Safety rule (AGENTS.md rule 1): nothing the wearer needs may wait for this class. It never throws,
/// never blocks its caller, and drops events rather than queueing them if the bot is slow or down.
/// The obstacle voice warning, the model and the device connections do not depend on it in any way.
///
/// It is switched off unless a device key is configured, so the app behaves exactly as before until then.
/// Configure it with %LOCALAPPDATA%\Pathguide\alert-bot.json, for example
///   { "url": "http://127.0.0.1:8787", "deviceKey": "the device_key from alerts/config.json" }
/// or the environment variables PATHGUIDE_BOT_URL and PATHGUIDE_DEVICE_KEY.
/// </summary>
internal sealed class BotNotifier : IDisposable
{
    private const long HeartbeatEveryMs = 5_000;   // PROTOCOL.md: a heartbeat every 5 to 10 s while the device link is up
    private const long LogEveryMs = 60_000;        // a problem is reported once a minute, not on every event
    private const int MaxInFlight = 8;             // beyond this the bot is clearly stuck: drop, do not pile up

    private static readonly JsonSerializerOptions JsonOptions = new() { PropertyNameCaseInsensitive = true };

    private readonly HttpClient _http;
    private readonly Uri _eventUri;
    private readonly Action<string>? _log;
    private long _lastHeartbeat = long.MinValue;
    private long _lastLog = long.MinValue;
    private int _inFlight;

    /// <summary>Posts that have been started and have not finished yet (for tests).</summary>
    public int Pending => Volatile.Read(ref _inFlight);

    public BotNotifier(string baseUrl, string deviceKey, Action<string>? log = null, HttpMessageHandler? handler = null)
    {
        if (!Uri.TryCreate(baseUrl.TrimEnd('/') + "/event", UriKind.Absolute, out var uri) ||
            (uri.Scheme != Uri.UriSchemeHttp && uri.Scheme != Uri.UriSchemeHttps))
            throw new ArgumentException("The bot address must be an http or https address, for example http://127.0.0.1:8787");
        if (string.IsNullOrWhiteSpace(deviceKey))
            throw new ArgumentException("A device key is required.");
        _eventUri = uri;
        _log = log;
        _http = new HttpClient(handler ?? new SocketsHttpHandler()) { Timeout = TimeSpan.FromSeconds(3) };
        _http.DefaultRequestHeaders.TryAddWithoutValidation("X-Device-Key", deviceKey.Trim());
    }

    /// <summary>Reads the configuration. Returns null (and does nothing at all) when no device key is set.</summary>
    public static BotNotifier? FromConfig(Action<string>? log = null)
    {
        string? url = Environment.GetEnvironmentVariable("PATHGUIDE_BOT_URL");
        string? key = Environment.GetEnvironmentVariable("PATHGUIDE_DEVICE_KEY");
        try
        {
            // PATHGUIDE_ALERT_BOT_FILE names another settings file (used by the tests, or a shared folder)
            string file = Environment.GetEnvironmentVariable("PATHGUIDE_ALERT_BOT_FILE")
                          ?? Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Pathguide", "alert-bot.json");
            if (File.Exists(file))
            {
                var settings = JsonSerializer.Deserialize<Settings>(File.ReadAllText(file), JsonOptions);
                url = settings?.Url ?? url;
                key = settings?.DeviceKey ?? key;
            }
            if (string.IsNullOrWhiteSpace(key)) return null;
            return new BotNotifier(string.IsNullOrWhiteSpace(url) ? "http://127.0.0.1:8787" : url!, key!, log);
        }
        catch (Exception ex)
        {
            log?.Invoke($"Alert bot is not set up ({ex.Message}). See docs/INTEGRATION.md.");
            return null;
        }
    }

    /// <summary>"I am alive." Call it as often as you like, for example on every LiDAR reading: it posts at most every 5 s.</summary>
    public void Heartbeat(double? lat = null, double? lon = null, int? battery = null)
    {
        long now = Environment.TickCount64;
        long last = Interlocked.Read(ref _lastHeartbeat);
        if (last != long.MinValue && now - last < HeartbeatEveryMs) return;
        if (Interlocked.CompareExchange(ref _lastHeartbeat, now, last) != last) return;   // another thread just did it
        Post("heartbeat", null, null, lat, lon, battery);
    }

    /// <summary>A hazard worth telling caregivers about. Today the bot knows one kind: "obstacle_close".</summary>
    public void Hazard(string kind, int? distanceCm = null, double? lat = null, double? lon = null, int? battery = null) =>
        Post("hazard", kind, distanceCm, lat, lon, battery);

    /// <summary>The SOS button was pressed. Needs firmware that sends SOS (docs/PROTOCOL.md section 4, proposed).</summary>
    public void Sos(double? lat = null, double? lon = null, int? battery = null) =>
        Post("sos", null, null, lat, lon, battery);

    private void Post(string type, string? hazard, int? distanceCm, double? lat, double? lon, int? battery)
    {
        // "source" is left out on purpose: no source means a real device. Only the fake device says "mock".
        var body = new Dictionary<string, object> { ["type"] = type };
        if (hazard != null) body["hazard"] = hazard;
        if (distanceCm is int d) body["distance_cm"] = d;
        if (lat is double la && lon is double lo) { body["lat"] = Math.Round(la, 6); body["lon"] = Math.Round(lo, 6); }   // both or neither
        if (battery is int b) body["battery"] = b;

        if (Interlocked.Increment(ref _inFlight) > MaxInFlight)
        {
            Interlocked.Decrement(ref _inFlight);
            return;
        }
        _ = Task.Run(async () =>
        {
            try
            {
                using var content = new StringContent(JsonSerializer.Serialize(body), Encoding.UTF8, "application/json");
                using var response = await _http.PostAsync(_eventUri, content).ConfigureAwait(false);
                if (!response.IsSuccessStatusCode)
                {
                    string why = (await response.Content.ReadAsStringAsync().ConfigureAwait(false)).Trim();
                    Note($"the alert bot answered {(int)response.StatusCode}: {(why.Length > 120 ? why[..120] : why)}");
                }
            }
            catch (Exception ex)
            {
                Note($"the alert bot is not reachable ({ex.GetType().Name}: {ex.Message})");
            }
            finally
            {
                Interlocked.Decrement(ref _inFlight);
            }
        });
    }

    private void Note(string problem)
    {
        long now = Environment.TickCount64;
        long last = Interlocked.Read(ref _lastLog);
        if (last != long.MinValue && now - last < LogEveryMs) return;
        if (Interlocked.CompareExchange(ref _lastLog, now, last) != last) return;
        try { _log?.Invoke($"Caregiver alerts: {problem}. The wearer's warnings are not affected. See docs/INTEGRATION.md."); }
        catch { /* logging must never break anything */ }
    }

    public void Dispose() => _http.Dispose();

    private sealed record Settings(string? Url, string? DeviceKey);
}
