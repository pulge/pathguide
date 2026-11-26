using Pathguide;

int failed = 0;

void Check(string name, bool condition)
{
    if (condition)
    {
        Console.WriteLine("PASS " + name);
    }
    else
    {
        Console.WriteLine("FAIL " + name);
        failed++;
    }
}

// Deterministic clocks so uptime and per-event durations are independently verifiable.
DateTimeOffset wallNow = new(2026, 11, 26, 14, 0, 0, TimeSpan.FromHours(8));
TimeSpan uptimeNow = TimeSpan.Zero;

var logger = new ResponseSessionLogger(
    wallClock: () => wallNow,
    uptimeClock: () => uptimeNow);

// 1. Initial summary has zero events and separate startup uptime.
uptimeNow = TimeSpan.FromSeconds(12);
var empty = logger.GetSummary();
Check("initial summary reports 0 events and live uptime", empty.TotalEvents == 0 && empty.SessionUptime == TimeSpan.FromSeconds(12) && empty.LastDurationMs == null);

// 2. Person detection (camera AI)
wallNow = wallNow.AddSeconds(30);
uptimeNow = TimeSpan.FromSeconds(30);
var e1 = logger.Record(
    source: "ESP32",
    summary: "NOT SAFE TO CONTINUE. PATH: person walking ahead. ACTION: SLOW DOWN.",
    responseDurationMs: 420,
    measurementStart: "frame received on server",
    measurementEnd: "AI verdict rendered & voice queued",
    responseChannel: ResponseSessionLogger.DescribeResponseChannel(true, true),
    aiInferenceMs: 390,
    distanceCm: 210);

Check("classifies person detection accurately", e1.Category == DetectionCategory.Person);
Check("keeps server uptime (30s) separate from response duration (420 ms)", e1.SessionElapsed == TimeSpan.FromSeconds(30) && e1.ResponseDurationMs == 420);
Check("defaults to server-only scope (never claims unmeasured end-to-end)", e1.Scope == TimingScope.ServerOnly);
Check("combines Windows + ESP32 voice channel cleanly", e1.ResponseChannel == "Windows + ESP32 voice");

// 3. Attach first PCM sent (T_server) keeps ServerOnly scope
var updated = logger.AttachFirstPcmSent(e1.Sequence, 465);
Check("AttachFirstPcmSent records T_server socket send while staying ServerOnly",
    updated != null && updated.FirstPcmSentMs == 465 && updated.Scope == TimingScope.ServerOnly && updated.MeasurementEnd.Contains("T_server"));

// 4. Vehicle detection
wallNow = wallNow.AddSeconds(20);
uptimeNow = TimeSpan.FromSeconds(50);
var e2 = logger.Record(
    source: "ESP32",
    summary: "NOT SAFE TO CONTINUE. PATH: car approaching from left. ACTION: STOP.",
    responseDurationMs: 510,
    measurementStart: "frame received on server",
    measurementEnd: "AI verdict rendered & voice queued",
    responseChannel: ResponseSessionLogger.DescribeResponseChannel(false, true),
    aiInferenceMs: 480);
Check("classifies vehicle detection accurately", e2.Category == DetectionCategory.Vehicle && e2.ResponseChannel == "ESP32 voice");

// 5. LiDAR proximity hazard
wallNow = wallNow.AddSeconds(15);
uptimeNow = TimeSpan.FromSeconds(65);
var e3 = logger.Record(
    source: "LiDAR safety alert",
    summary: "ACTION: STOP. Camera analysis requested.",
    responseDurationMs: 6,
    measurementStart: "LiDAR reading received on server",
    measurementEnd: "safety alert rendered & voice queued",
    responseChannel: ResponseSessionLogger.DescribeResponseChannel(true, false),
    distanceCm: 85);
Check("classifies LiDAR safety alert as Hazard with distance", e3.Category == DetectionCategory.Hazard && e3.DistanceCm == 85);

// 6. Object detection
wallNow = wallNow.AddSeconds(10);
uptimeNow = TimeSpan.FromSeconds(75);
var e4 = logger.Record(
    source: "Webcam",
    summary: "SAFE TO CONTINUE. PATH: chair on the right side. ACTION: KEEP LEFT.",
    responseDurationMs: 310,
    measurementStart: "frame received on server",
    measurementEnd: "AI verdict rendered",
    responseChannel: ResponseSessionLogger.DescribeResponseChannel(false, false));
Check("classifies chair as Object and display-only channel", e4.Category == DetectionCategory.Object && e4.ResponseChannel == "Display only (voice off)");

// 7. Clear path & Red stoplight override
var e5 = logger.Record(
    source: "ESP32",
    summary: "SAFE TO CONTINUE. PATH: open hallway ahead. ACTION: CONTINUE.",
    responseDurationMs: 290,
    measurementStart: "frame received on server",
    measurementEnd: "AI verdict rendered & voice queued",
    responseChannel: "Windows voice");
Check("classifies safe clear path as Clear", e5.Category == DetectionCategory.Clear);

var e6 = logger.Record(
    source: "Wi-Fi stoplight",
    summary: "Signal state: RED",
    responseDurationMs: 4,
    measurementStart: "stoplight packet received on server",
    measurementEnd: "signal alert rendered & voice queued",
    responseChannel: "Windows voice",
    stoplightState: "RED");
Check("classifies RED stoplight as Hazard", e6.Category == DetectionCategory.Hazard);

// 8. Formatted entry explicitly states uptime, response duration, start->end, and server-only notice
string formatted = ResponseSessionLogger.FormatEntryBlock(updated!);
Check("formatted entry displays uptime, T_server, start->end, and honest server-only label",
    formatted.Contains("Uptime +00:00:30") &&
    formatted.Contains("Response (T_server): 420 ms") &&
    formatted.Contains("First PCM sent: 465 ms") &&
    formatted.Contains("server-only; band playback/vibration timing unavailable") &&
    formatted.Contains("frame received on server -> first PCM byte sent to ESP32"));

// 9. Summary statistics (durations sorted: 4, 6, 290, 310, 420, 510 -> mean = 256.7, median = 300.0, min = 4, max = 510)
uptimeNow = TimeSpan.FromMinutes(2);
var summary = logger.GetSummary();
Check("summary counts categories and computes accurate mean/median/min/max",
    summary.TotalEvents == 6 &&
    summary.PeopleCount == 1 &&
    summary.VehicleCount == 1 &&
    summary.HazardCount == 2 &&
    summary.ObjectCount == 1 &&
    summary.ClearCount == 1 &&
    summary.MinDurationMs == 4 &&
    summary.MaxDurationMs == 510 &&
    summary.MedianDurationMs == 300.0 &&
    summary.MeanDurationMs == 256.7 &&
    summary.SessionUptime == TimeSpan.FromMinutes(2));

// 10. CSV export includes headers, server_only scope, and RFC 4180 escaping
var e7 = logger.Record(
    source: "ESP32",
    summary: "NOT SAFE, \"curb\" ahead",
    responseDurationMs: 350,
    measurementStart: "frame received on server",
    measurementEnd: "AI verdict rendered",
    responseChannel: "Windows voice");
string csv = logger.ExportCsv();
string[] csvLines = csv.Split('\n', StringSplitOptions.RemoveEmptyEntries);
Check("CSV export produces header + 7 rows with proper quoting and server_only scope",
    csvLines.Length == 8 &&
    csvLines[0].StartsWith("seq,wall_time_iso,uptime_sec,category,source,response_ms") &&
    csv.Contains(",server_only,") &&
    csv.Contains("\"NOT SAFE, \"\"curb\"\" ahead\""));

// 11. Clear removes events while preserving session start time / uptime
uptimeNow = TimeSpan.FromMinutes(3);
logger.Clear();
var afterClear = logger.GetSummary();
Check("Clear resets event list while preserving SessionStartedAt and live uptime",
    afterClear.TotalEvents == 0 &&
    afterClear.SessionStartedAt == logger.SessionStartedAt &&
    afterClear.SessionUptime == TimeSpan.FromMinutes(3));

// 12. Thread safety under concurrent recording
var tasks = Enumerable.Range(0, 4).Select(t => Task.Run(() =>
{
    for (int i = 0; i < 50; i++)
    {
        logger.Record(
            source: $"Thread{t}",
            summary: i % 2 == 0 ? "person ahead" : "chair on right",
            responseDurationMs: 100 + i,
            measurementStart: "frame received",
            measurementEnd: "verdict rendered",
            responseChannel: "Display only");
    }
})).ToArray();
await Task.WhenAll(tasks);
Check("concurrent multi-thread logging preserves all 200 records cleanly",
    logger.Snapshot().Count == 200 && logger.GetSummary().PeopleCount == 100 && logger.GetSummary().ObjectCount == 100);

// 13. Built-in NoiseRelayServer HTTP contract, obstacle priority, cooldowns & mid-pattern cancel
bool bandConnected = false;
bool audioConnected = false;
bool obstacleActive = false;
var motorPulses = new List<int>();
var spokenClips = new List<string>();
NoiseAlertTriggered? lastTriggered = null;

using var relay = new NoiseRelayServer(
    isBandConnected: () => bandConnected,
    isAudioConnected: () => audioConnected,
    isObstacleActive: () => obstacleActive,
    sendMotorAsync: ms =>
    {
        lock (motorPulses) { motorPulses.Add(ms); }
        return Task.FromResult(true);
    },
    sendVoiceAsync: (spoken, pcm) =>
    {
        if (!audioConnected || pcm.Length == 0) return Task.FromResult(false);
        lock (spokenClips) { spokenClips.Add(spoken); }
        return Task.FromResult(true);
    },
    onTriggered: ev => lastTriggered = ev,
    cooldownOverridesSec: new Dictionary<string, double> { ["crowd"] = 30.0, ["spike"] = 5.0 },
    pulseGapMs: 10);

bool started = relay.Start(port: 0, bindAddress: System.Net.IPAddress.Loopback);
Check("NoiseRelayServer starts cleanly on an ephemeral loopback port", started && relay.IsListening && relay.ListeningPort > 0);

using var http = new HttpClient { BaseAddress = new Uri($"http://127.0.0.1:{relay.ListeningPort}") };

var health1 = await http.GetStringAsync("/health");
Check("GET /health reports band=false, audio=false, owner=pathguide-desktop when disconnected",
    health1.Contains("\"band\":false") && health1.Contains("\"audio\":false") && health1.Contains("\"owner\":\"pathguide-desktop\""));

using (var r = await http.PostAsync("/noise", new StringContent("{\"kind\":\"crowd\"}", System.Text.Encoding.UTF8, "application/json")))
{
    string body = await r.Content.ReadAsStringAsync();
    Check("POST /noise when band disconnected returns sent=false and reason='band not connected'",
        r.StatusCode == System.Net.HttpStatusCode.OK && body.Contains("\"sent\":false") && body.Contains("band not connected"));
}

bandConnected = true;
audioConnected = true;
obstacleActive = true;
using (var r = await http.PostAsync("/noise", new StringContent("{\"kind\":\"crowd\"}", System.Text.Encoding.UTF8, "application/json")))
{
    string body = await r.Content.ReadAsStringAsync();
    Check("POST /noise drops alert while local obstacle warning is active (AGENTS.md Rule 1)",
        r.StatusCode == System.Net.HttpStatusCode.OK && body.Contains("\"sent\":false") && body.Contains("\"reason\":\"obstacle\"") && motorPulses.Count == 0);
}

obstacleActive = false;
using (var r = await http.PostAsync("/noise", new StringContent("{\"kind\":\"crowd\"}", System.Text.Encoding.UTF8, "application/json")))
{
    string body = await r.Content.ReadAsStringAsync();
    // Wait briefly for remaining crowd pattern pulses (200+10+200+10 ms)
    await Task.Delay(500);
    int pulseCount;
    string clipText;
    lock (motorPulses) { pulseCount = motorPulses.Count; }
    lock (spokenClips) { clipText = spokenClips.FirstOrDefault() ?? ""; }
    Check("POST /noise crowd fires 3x200ms vibration + 'Crowded area.' voice PCM and notifies callback",
        r.StatusCode == System.Net.HttpStatusCode.OK &&
        body.Contains("\"sent\":true") &&
        body.Contains("\"kind\":\"crowd\"") &&
        body.Contains("\"voice\":true") &&
        pulseCount == 3 &&
        clipText == "Crowded area." &&
        lastTriggered?.Kind == "crowd");
}

using (var r = await http.PostAsync("/noise", new StringContent("{\"kind\":\"crowd\"}", System.Text.Encoding.UTF8, "application/json")))
{
    string body = await r.Content.ReadAsStringAsync();
    Check("second crowd alert inside cooldown returns sent=false with reason='cooldown'",
        r.StatusCode == System.Net.HttpStatusCode.OK && body.Contains("\"sent\":false") && body.Contains("\"reason\":\"cooldown\""));
}

using (var r = await http.PostAsync("/noise", new StringContent("{\"kind\":\"spike\"}", System.Text.Encoding.UTF8, "application/json")))
{
    string body = await r.Content.ReadAsStringAsync();
    bool has400;
    bool hasLoud;
    lock (motorPulses) { has400 = motorPulses.Contains(400); }
    lock (spokenClips) { hasLoud = spokenClips.Contains("Loud noise."); }
    Check("POST /noise spike fires 400ms motor + 'Loud noise.' independently of crowd cooldown",
        r.StatusCode == System.Net.HttpStatusCode.OK && body.Contains("\"sent\":true") && body.Contains("\"kind\":\"spike\"") && has400 && hasLoud);
}

using (var badKind = await http.PostAsync("/noise", new StringContent("{\"kind\":\"siren\"}", System.Text.Encoding.UTF8, "application/json")))
using (var badPath = await http.GetAsync("/unknown"))
{
    Check("invalid kind returns 400 and unknown route returns 404",
        badKind.StatusCode == System.Net.HttpStatusCode.BadRequest && badPath.StatusCode == System.Net.HttpStatusCode.NotFound);
}

Console.WriteLine("DONE");
return failed == 0 ? 0 : 1;
