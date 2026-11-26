using System.Diagnostics;
using System.Globalization;
using System.Text;
using System.Text.RegularExpressions;

namespace Pathguide;

internal enum DetectionCategory
{
    Hazard,
    Person,
    Vehicle,
    Object,
    Stoplight,
    Clear,
    General
}

internal enum TimingScope
{
    ServerOnly,
    EndToEndVerified
}

internal sealed record ResponseLogEntry(
    int Sequence,
    DateTimeOffset OccurredAt,
    TimeSpan SessionElapsed,
    string Source,
    DetectionCategory Category,
    long ResponseDurationMs,
    long? AiInferenceMs,
    long? FirstPcmSentMs,
    TimingScope Scope,
    string MeasurementStart,
    string MeasurementEnd,
    string ResponseChannel,
    int? DistanceCm,
    string? StoplightState,
    string Summary);

internal sealed record ResponseSessionSummary(
    DateTimeOffset SessionStartedAt,
    TimeSpan SessionUptime,
    int TotalEvents,
    int PeopleCount,
    int VehicleCount,
    int HazardCount,
    int ObjectCount,
    int StoplightCount,
    int ClearCount,
    long? LastDurationMs,
    double? MeanDurationMs,
    double? MedianDurationMs,
    double? P95DurationMs,
    long? MinDurationMs,
    long? MaxDurationMs);

/// <summary>
/// Thread-safe session logger for the PathGuide Windows desktop server (docs/SPEC.md, docs/TESTING.md).
///
/// Design guardrails:
/// - Session uptime (elapsed since server startup) is tracked strictly separately from per-event
///   response durations.
/// - Every timing entry states explicit start and end measurement points and labels server-only
///   measurements honestly rather than claiming unmeasured end-to-end band audio/vibration delivery.
/// - Purely observational: never alters detection rules, prompts, thresholds, or alert wording,
///   and never blocks safety warnings.
/// </summary>
internal sealed class ResponseSessionLogger
{
    public const int DefaultMaxEntries = 2000;

    private static readonly Regex PersonPattern = new(
        @"\b(person|people|pedestrian|pedestrians|crowd|crowded|man|woman|child|children|walker|bystander|passerby)\b",
        RegexOptions.IgnoreCase | RegexOptions.Compiled);

    private static readonly Regex VehiclePattern = new(
        @"\b(vehicle|vehicles|car|cars|truck|trucks|bus|buses|motorcycle|motorbike|bike|bicycle|tricycle|jeepney|van|scooter|traffic)\b",
        RegexOptions.IgnoreCase | RegexOptions.Compiled);

    private static readonly Regex HazardPattern = new(
        @"\b(hazard|hazards|stairs|stair|staircase|steps|drop|hole|pothole|wet|slippery|fire|smoke|obstacle|obstruction|blocked|blocking|danger|dangerous|curb|edge|pole|post|not safe|stop)\b",
        RegexOptions.IgnoreCase | RegexOptions.Compiled);

    private static readonly Regex ObjectPattern = new(
        @"\b(door|chair|table|wall|bench|bag|box|sign|gate|fence|railing|column|pillar|trash|bin|cone|cart|object|furniture|barrier)\b",
        RegexOptions.IgnoreCase | RegexOptions.Compiled);

    private readonly object _gate = new();
    private readonly List<ResponseLogEntry> _entries = [];
    private readonly Func<DateTimeOffset> _wallClock;
    private readonly Func<TimeSpan> _uptimeClock;
    private readonly int _maxEntries;
    private int _nextSequence;

    public DateTimeOffset SessionStartedAt { get; }

    public ResponseSessionLogger(
        Func<DateTimeOffset>? wallClock = null,
        Func<TimeSpan>? uptimeClock = null,
        int maxEntries = DefaultMaxEntries)
    {
        _wallClock = wallClock ?? (() => DateTimeOffset.Now);
        if (uptimeClock != null)
        {
            _uptimeClock = uptimeClock;
        }
        else
        {
            var sw = Stopwatch.StartNew();
            _uptimeClock = () => sw.Elapsed;
        }
        _maxEntries = Math.Max(10, maxEntries);
        SessionStartedAt = _wallClock();
    }

    public TimeSpan CurrentUptime => NonNegative(_uptimeClock());

    public static DetectionCategory ClassifyCategory(
        string summary,
        string source,
        string? stoplightState = null)
    {
        string text = summary ?? string.Empty;
        string src = source ?? string.Empty;

        if (src.Contains("LiDAR", StringComparison.OrdinalIgnoreCase) &&
            !src.StartsWith("ESP32 +", StringComparison.OrdinalIgnoreCase))
        {
            return DetectionCategory.Hazard;
        }

        if (string.Equals(stoplightState, "RED", StringComparison.OrdinalIgnoreCase) ||
            string.Equals(stoplightState, "YELLOW", StringComparison.OrdinalIgnoreCase))
        {
            return DetectionCategory.Hazard;
        }

        if (PersonPattern.IsMatch(text)) return DetectionCategory.Person;
        if (VehiclePattern.IsMatch(text)) return DetectionCategory.Vehicle;
        if (HazardPattern.IsMatch(text)) return DetectionCategory.Hazard;
        if (ObjectPattern.IsMatch(text)) return DetectionCategory.Object;

        if (src.Contains("stoplight", StringComparison.OrdinalIgnoreCase))
            return DetectionCategory.Stoplight;

        if (text.Contains("SAFE TO CONTINUE", StringComparison.OrdinalIgnoreCase) ||
            text.Contains("clear", StringComparison.OrdinalIgnoreCase))
        {
            return DetectionCategory.Clear;
        }

        return DetectionCategory.General;
    }

    public static string DescribeResponseChannel(bool windowsVoiceOn, bool esp32AudioConnected)
    {
        if (windowsVoiceOn && esp32AudioConnected) return "Windows + ESP32 voice";
        if (esp32AudioConnected) return "ESP32 voice";
        if (windowsVoiceOn) return "Windows voice";
        return "Display only (voice off)";
    }

    public ResponseLogEntry Record(
        string source,
        string summary,
        long responseDurationMs,
        string measurementStart,
        string measurementEnd,
        string responseChannel,
        DetectionCategory? category = null,
        long? aiInferenceMs = null,
        long? firstPcmSentMs = null,
        TimingScope scope = TimingScope.ServerOnly,
        int? distanceCm = null,
        string? stoplightState = null)
    {
        long safeDuration = Math.Max(0, responseDurationMs);
        long? safeAiMs = aiInferenceMs is long a ? Math.Max(0, a) : null;
        long? safePcmMs = firstPcmSentMs is long p ? Math.Max(0, p) : null;
        DetectionCategory resolvedCategory = category ?? ClassifyCategory(summary, source, stoplightState);

        lock (_gate)
        {
            int seq = ++_nextSequence;
            var entry = new ResponseLogEntry(
                Sequence: seq,
                OccurredAt: _wallClock(),
                SessionElapsed: NonNegative(_uptimeClock()),
                Source: string.IsNullOrWhiteSpace(source) ? "Server" : source.Trim(),
                Category: resolvedCategory,
                ResponseDurationMs: safeDuration,
                AiInferenceMs: safeAiMs,
                FirstPcmSentMs: safePcmMs,
                Scope: scope,
                MeasurementStart: measurementStart,
                MeasurementEnd: measurementEnd,
                ResponseChannel: responseChannel,
                DistanceCm: distanceCm is > 0 ? distanceCm : null,
                StoplightState: string.IsNullOrWhiteSpace(stoplightState) ? null : stoplightState.Trim(),
                Summary: (summary ?? string.Empty).Trim());

            _entries.Add(entry);
            if (_entries.Count > _maxEntries)
                _entries.RemoveAt(0);
            return entry;
        }
    }

    /// <summary>
    /// Attaches the measured T_server time (server receipt to first PCM byte sent to the ESP32 socket)
    /// once PCM synthesis completes. Scope remains ServerOnly because a socket send does not prove
    /// physical audio playback on the band.
    /// </summary>
    public ResponseLogEntry? AttachFirstPcmSent(int sequence, long firstPcmSentMs)
    {
        long safeMs = Math.Max(0, firstPcmSentMs);
        lock (_gate)
        {
            for (int i = _entries.Count - 1; i >= 0; i--)
            {
                if (_entries[i].Sequence != sequence) continue;
                var updated = _entries[i] with
                {
                    FirstPcmSentMs = safeMs,
                    MeasurementEnd = "first PCM byte sent to ESP32 (T_server)"
                };
                _entries[i] = updated;
                return updated;
            }
        }
        return null;
    }

    public IReadOnlyList<ResponseLogEntry> Snapshot()
    {
        lock (_gate)
        {
            return _entries.ToArray();
        }
    }

    /// <summary>
    /// Clears recorded events in the view while preserving SessionStartedAt and server uptime.
    /// </summary>
    public void Clear()
    {
        lock (_gate)
        {
            _entries.Clear();
        }
    }

    public ResponseSessionSummary GetSummary()
    {
        ResponseLogEntry[] items;
        lock (_gate)
        {
            items = _entries.ToArray();
        }

        TimeSpan uptime = CurrentUptime;
        if (items.Length == 0)
        {
            return new ResponseSessionSummary(
                SessionStartedAt, uptime, 0, 0, 0, 0, 0, 0, 0,
                null, null, null, null, null, null);
        }

        int people = 0, vehicles = 0, hazards = 0, objects = 0, stoplight = 0, clear = 0;
        var durations = new long[items.Length];
        long sum = 0;
        for (int i = 0; i < items.Length; i++)
        {
            switch (items[i].Category)
            {
                case DetectionCategory.Person: people++; break;
                case DetectionCategory.Vehicle: vehicles++; break;
                case DetectionCategory.Hazard: hazards++; break;
                case DetectionCategory.Object: objects++; break;
                case DetectionCategory.Stoplight: stoplight++; break;
                case DetectionCategory.Clear: clear++; break;
            }
            long d = items[i].ResponseDurationMs;
            durations[i] = d;
            sum += d;
        }

        long last = items[^1].ResponseDurationMs;
        Array.Sort(durations);
        double mean = (double)sum / durations.Length;
        double median = Percentile(durations, 0.50);
        double p95 = Percentile(durations, 0.95);

        return new ResponseSessionSummary(
            SessionStartedAt: SessionStartedAt,
            SessionUptime: uptime,
            TotalEvents: items.Length,
            PeopleCount: people,
            VehicleCount: vehicles,
            HazardCount: hazards,
            ObjectCount: objects,
            StoplightCount: stoplight,
            ClearCount: clear,
            LastDurationMs: last,
            MeanDurationMs: Math.Round(mean, 1),
            MedianDurationMs: Math.Round(median, 1),
            P95DurationMs: Math.Round(p95, 1),
            MinDurationMs: durations[0],
            MaxDurationMs: durations[^1]);
    }

    public static string FormatUptime(TimeSpan elapsed)
    {
        TimeSpan safe = NonNegative(elapsed);
        int totalHours = (int)safe.TotalHours;
        return $"{totalHours:00}:{safe.Minutes:00}:{safe.Seconds:00}";
    }

    public static string FormatEntryBlock(ResponseLogEntry entry, string? extraDetails = null)
    {
        string scopeLabel = entry.Scope == TimingScope.EndToEndVerified
            ? "end-to-end verified"
            : "server-only; band playback/vibration timing unavailable";

        var sb = new StringBuilder();
        sb.Append('[');
        sb.Append(entry.OccurredAt.ToString("HH:mm:ss.fff", CultureInfo.InvariantCulture));
        sb.Append(" | Uptime +");
        sb.Append(FormatUptime(entry.SessionElapsed));
        sb.Append("] #");
        sb.Append(entry.Sequence);
        sb.Append(" • ");
        sb.Append(entry.Category.ToString().ToUpperInvariant());
        sb.Append(" • ");
        sb.AppendLine(entry.Source);

        sb.Append("Response (T_server): ");
        sb.Append(entry.ResponseDurationMs);
        sb.Append(" ms");
        if (entry.AiInferenceMs is long aiMs)
        {
            sb.Append(" (AI ");
            sb.Append(aiMs);
            sb.Append(" ms)");
        }
        if (entry.FirstPcmSentMs is long pcmMs)
        {
            sb.Append(" • First PCM sent: ");
            sb.Append(pcmMs);
            sb.Append(" ms");
        }
        sb.Append(" [");
        sb.Append(scopeLabel);
        sb.AppendLine("]");

        sb.Append("Measured: ");
        sb.Append(entry.MeasurementStart);
        sb.Append(" -> ");
        sb.Append(entry.MeasurementEnd);
        sb.Append(" • Output: ");
        sb.AppendLine(entry.ResponseChannel);

        if (!string.IsNullOrWhiteSpace(extraDetails))
            sb.Append(extraDetails);

        sb.AppendLine(entry.Summary);
        return sb.ToString();
    }

    public static string FormatMetricsSummary(ResponseSessionSummary summary)
    {
        string timing = summary.TotalEvents == 0
            ? "T_server (server-only): waiting for events"
            : $"T_server (server-only): last {summary.LastDurationMs} ms • avg {summary.MeanDurationMs:F0} ms • p95 {summary.P95DurationMs:F0} ms";
        return $"{timing}  •  People {summary.PeopleCount} • Vehicles {summary.VehicleCount} • Hazards {summary.HazardCount} • Objects {summary.ObjectCount}";
    }

    public string ExportCsv()
    {
        ResponseLogEntry[] items = Snapshot().ToArray();
        var sb = new StringBuilder();
        sb.AppendLine("seq,wall_time_iso,uptime_sec,category,source,response_ms,ai_inference_ms,first_pcm_sent_ms,timing_scope,start_point,end_point,response_channel,distance_cm,stoplight_state,summary");
        foreach (ResponseLogEntry e in items)
        {
            sb.Append(e.Sequence).Append(',');
            sb.Append(CsvEscape(e.OccurredAt.ToString("O", CultureInfo.InvariantCulture))).Append(',');
            sb.Append(e.SessionElapsed.TotalSeconds.ToString("F3", CultureInfo.InvariantCulture)).Append(',');
            sb.Append(e.Category).Append(',');
            sb.Append(CsvEscape(e.Source)).Append(',');
            sb.Append(e.ResponseDurationMs).Append(',');
            sb.Append(e.AiInferenceMs?.ToString(CultureInfo.InvariantCulture) ?? string.Empty).Append(',');
            sb.Append(e.FirstPcmSentMs?.ToString(CultureInfo.InvariantCulture) ?? string.Empty).Append(',');
            sb.Append(e.Scope == TimingScope.EndToEndVerified ? "end_to_end_verified" : "server_only").Append(',');
            sb.Append(CsvEscape(e.MeasurementStart)).Append(',');
            sb.Append(CsvEscape(e.MeasurementEnd)).Append(',');
            sb.Append(CsvEscape(e.ResponseChannel)).Append(',');
            sb.Append(e.DistanceCm?.ToString(CultureInfo.InvariantCulture) ?? string.Empty).Append(',');
            sb.Append(CsvEscape(e.StoplightState ?? string.Empty)).Append(',');
            sb.AppendLine(CsvEscape(e.Summary));
        }
        return sb.ToString();
    }

    private static string CsvEscape(string value)
    {
        if (value.IndexOfAny([',', '"', '\r', '\n']) < 0) return value;
        return "\"" + value.Replace("\"", "\"\"") + "\"";
    }

    private static double Percentile(long[] sorted, double p)
    {
        if (sorted.Length == 0) return 0;
        if (sorted.Length == 1) return sorted[0];
        double rank = p * (sorted.Length - 1);
        int lower = (int)Math.Floor(rank);
        int upper = (int)Math.Ceiling(rank);
        if (lower == upper) return sorted[lower];
        return sorted[lower] + (sorted[upper] - sorted[lower]) * (rank - lower);
    }

    private static TimeSpan NonNegative(TimeSpan ts) => ts < TimeSpan.Zero ? TimeSpan.Zero : ts;
}
