using System.Diagnostics;
using BADGEv3;
using BADGEv3.Streaming;
using Microsoft.UI;
using Microsoft.UI.Dispatching;
using Microsoft.UI.Windowing;
using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Controls;
using Microsoft.UI.Xaml.Media;
using Microsoft.UI.Xaml.Media.Imaging;
using OpenCvSharp;
using Windows.Graphics;
using Windows.Storage.Pickers;
using Windows.Storage.Streams;
using WinRT.Interop;

namespace Pathguide;

public sealed partial class MainWindow : Microsoft.UI.Xaml.Window
{
    private readonly SmolVlmServer _server = new();
    private SmolVlmClient? _client;
    private readonly VoiceAnnouncer _voice = new();
    // Caregiver alerts (docs/INTEGRATION.md). Null, and so inert, unless alert-bot.json is set up.
    private BotNotifier? _bot;
    // Built-in phone noise relay on TCP 8790 (same API as alerts/band_relay.py) so this app is the single ESP32 band owner.
    private NoiseRelayServer? _noiseRelay;
    private long _lastObstacleTick;
    private readonly ResponseSessionLogger _responseLog = new();
    private DispatcherQueueTimer? _uptimeTimer;
    private int _pendingPcmLogSeq;
    private long _pendingPcmStartTick;
    private readonly CancellationTokenSource _windowCts = new();
    private StreamClient? _streamClient;
    private Esp32AudioClient? _audioClient;
    private Esp32LidarClient? _lidarClient;
    private StoplightWifiClient? _stoplightClient;
    private bool _changingAudioToggle;
    private CancellationTokenSource? _cameraCts;
    private Task? _cameraTask;
    private int _analysisBusy;
    private int _previewQueued;
    private long _lastEsp32PreviewAt;
    private long _lastBrightnessCheckAt;
    private int _brightnessCheckBusy;
    private volatile bool _flashlightOn;
    private int _analysisIntervalSeconds = 3;
    private int _lidarSafeDistanceCm = 120;
    private string _lidarUnit = "cm";
    private bool _changingLidarSettings;
    private volatile bool _guardrailsEnabled = true;
    private string _guardrailsPolicy = NavigationGuardrails.DefaultEditablePolicy;
    private string _promptText = "Guide the user through the visible path. Prioritize immediate obstructions, hazards, people, and vehicles.";
    private DateTime _lastAnalysis = DateTime.MinValue;
    private DateTime _lastProximityAnalysis = DateTime.MinValue;
    private DateTime _lastMotorPulse = DateTime.MinValue;
    private byte[]? _latestEsp32Frame;
    private int _latestLidarDistanceCm;
    private volatile string _stoplightState = "ABSENT";
    private volatile bool _stoplightPresent;
    private volatile bool _stoplightConnected;
    private int _stoplightRemainingSeconds;
    private volatile bool _stoplightAutomatic;

    public MainWindow()
    {
        InitializeComponent();
        LoadPreferences();
        ConfigureWindow();
        WireEvents();
    }

    private void ConfigureWindow()
    {
        ExtendsContentIntoTitleBar = true;
        SetTitleBar(AppTitleBar);
        try { SystemBackdrop = new MicaBackdrop(); } catch { }

        IntPtr hwnd = WindowNative.GetWindowHandle(this);
        WindowId id = Win32Interop.GetWindowIdFromWindow(hwnd);
        AppWindow appWindow = AppWindow.GetFromWindowId(id);
        appWindow.SetIcon(Path.Combine(AppContext.BaseDirectory, "Assets", "Pathguide.ico"));
        if (appWindow.Presenter is OverlappedPresenter presenter)
            presenter.Maximize();
        else
            appWindow.Resize(new SizeInt32(1320, 820));
    }

    private void WireEvents()
    {
        _server.StatusChanged += status => Dispatch(() => SetStatus(status));
        StartAiButton.Click += async (_, _) => await ToggleAiAsync();
        LoadImageButton.Click += async (_, _) => await LoadImageAsync();
        CameraButton.Click += async (_, _) => await ToggleCameraAsync();
        Esp32Button.Click += async (_, _) => await ToggleEsp32Async();
        StoplightButton.Click += async (_, _) => await ToggleStoplightAsync();
        Esp32AudioToggle.Toggled += async (_, _) =>
        {
            await ToggleEsp32AudioAsync();
            SavePreferences();
        };
        Esp32VolumeSlider.ValueChanged += (_, args) =>
        {
            int percent = Math.Clamp((int)Math.Round(args.NewValue), 25, 200);
            Esp32VolumeText.Text = $"{percent}%";
            if (_audioClient != null) _audioClient.VolumePercent = percent;
            SavePreferences();
        };
        AutoFlashlightToggle.Toggled += async (_, _) =>
        {
            SavePreferences();
            if (!AutoFlashlightToggle.IsOn)
                await SetFlashlightAsync(false, "Auto flashlight disabled");
        };
        ClearButton.Click += (_, _) =>
        {
            _responseLog.Clear();
            ResultsBox.Text = string.Empty;
            RefreshSessionMetricsUi();
        };
        ExportLogButton.Click += async (_, _) => await ExportResponseLogCsvAsync();
        _uptimeTimer = DispatcherQueue.CreateTimer();
        _uptimeTimer.Interval = TimeSpan.FromSeconds(1);
        _uptimeTimer.Tick += (_, _) => RefreshSessionMetricsUi();
        _uptimeTimer.Start();
        RefreshSessionMetricsUi();
        ModelCombo.SelectionChanged += (_, _) => SavePreferences();
        BackendCombo.SelectionChanged += (_, _) => SavePreferences();
        CameraNumberBox.ValueChanged += (_, _) => SavePreferences();
        VoiceToggle.Toggled += (_, _) =>
        {
            _voice.Enabled = VoiceToggle.IsOn;
            SavePreferences();
        };
        Esp32AddressBox.TextChanged += (_, _) => SavePreferences();
        Esp32PortBox.ValueChanged += (_, _) => SavePreferences();
        StoplightAddressBox.TextChanged += (_, _) => SavePreferences();
        StoplightPortBox.ValueChanged += (_, _) => SavePreferences();
        LidarUnitCombo.SelectionChanged += (_, _) => ChangeLidarUnit();
        LidarSafeDistanceBox.ValueChanged += (_, _) => ChangeLidarSafeDistance();
        EditGuardrailsButton.Click += async (_, _) => await EditGuardrailsAsync();
        GuardrailsToggle.Toggled += (_, _) =>
        {
            _guardrailsEnabled = GuardrailsToggle.IsOn;
            SetStatus(_guardrailsEnabled
                ? "Navigation safety guardrails enabled."
                : "Navigation safety guardrails disabled.");
            SavePreferences();
        };
        _voice.PcmReady += OnVoicePcmReady;
        IntervalNumberBox.ValueChanged += (_, args) =>
        {
            _analysisIntervalSeconds = Math.Clamp((int)args.NewValue, 1, 30);
            SavePreferences();
        };
        PromptBox.TextChanged += (_, _) =>
        {
            _promptText = PromptBox.Text.Trim();
            SavePreferences();
        };
        Activated += async (_, args) =>
        {
            if (args.WindowActivationState != WindowActivationState.Deactivated && !_server.IsRunning)
                await StartAiAsync();
        };
        _bot = BotNotifier.FromConfig(message => Dispatch(() => SetStatus(message)));
        StartNoiseRelayIfEnabled();
        Closed += (_, _) => Shutdown();
    }

    private void StartNoiseRelayIfEnabled()
    {
        if (string.Equals(Environment.GetEnvironmentVariable("PATHGUIDE_DISABLE_NOISE_RELAY"), "1", StringComparison.Ordinal))
            return;

        int relayPort = NoiseRelayServer.DefaultPort;
        if (int.TryParse(Environment.GetEnvironmentVariable("PATHGUIDE_RELAY_PORT"), out int envPort) && envPort is > 0 and <= 65535)
            relayPort = envPort;

        var clips = new Dictionary<string, byte[]>(StringComparer.OrdinalIgnoreCase);
        byte[]? crowdPcm = VoiceAnnouncer.TrySynthesizePcm("Crowded area.");
        byte[]? spikePcm = VoiceAnnouncer.TrySynthesizePcm("Loud noise.");
        if (crowdPcm != null) clips["crowd"] = crowdPcm;
        if (spikePcm != null) clips["spike"] = spikePcm;

        _noiseRelay = new NoiseRelayServer(
            isBandConnected: () => _lidarClient?.IsConnected == true,
            isAudioConnected: () => _audioClient?.IsConnected == true,
            isObstacleActive: IsRecentObstacleActive,
            sendMotorAsync: async ms =>
            {
                Esp32LidarClient? lidar = _lidarClient;
                if (lidar == null || !lidar.IsConnected) return false;
                await lidar.PulseMotorAsync(ms).ConfigureAwait(false);
                return true;
            },
            sendVoiceAsync: async (spoken, pcm) =>
            {
                Esp32AudioClient? audio = _audioClient;
                if (audio?.IsConnected == true)
                {
                    await audio.SendPcmAsync(pcm).ConfigureAwait(false);
                    return true;
                }
                if (_voice.Enabled)
                    _voice.Announce(spoken);
                return false;
            },
            onTriggered: OnPhoneNoiseTriggered,
            log: msg => Dispatch(() => SetStatus(msg)),
            clips: clips);

        _noiseRelay.Start(relayPort);
    }

    private bool IsRecentObstacleActive()
    {
        long tick = Volatile.Read(ref _lastObstacleTick);
        return tick > 0 && Stopwatch.GetElapsedTime(tick).TotalSeconds < NoiseRelayServer.DefaultObstacleHoldSeconds;
    }

    private void OnPhoneNoiseTriggered(NoiseAlertTriggered alert)
    {
        Dispatch(() =>
        {
            string patternText = string.Join("+", alert.PatternPulsesMs) + " ms";
            string channel = alert.VoiceSent
                ? $"ESP32 speaker + Motor ({patternText})"
                : VoiceToggle.IsOn
                    ? $"Windows voice + Motor ({patternText})"
                    : $"Motor ({patternText})";
            ResponseLogEntry logEntry = _responseLog.Record(
                source: $"Phone noise ({alert.Kind})",
                summary: $"{alert.SpokenText} Motor {patternText}.",
                responseDurationMs: alert.ServerDurationMs,
                measurementStart: "POST /noise received on server",
                measurementEnd: alert.VoiceSent
                    ? "first motor command & voice PCM sent to band"
                    : "first motor command sent to band",
                responseChannel: channel,
                category: DetectionCategory.Hazard);
            if (alert.VoiceSent && alert.VoiceMs is double vMs)
                _responseLog.AttachFirstPcmSent(logEntry.Sequence, (long)Math.Round(vMs));

            ResultsBox.Text = ResponseSessionLogger.FormatEntryBlock(logEntry) + "\r\n" + ResultsBox.Text;
            RefreshSessionMetricsUi();
            SetStatus($"Phone noise ({alert.Kind}): motor {alert.MotorMs?.ToString("F1") ?? "--"} ms, voice {alert.VoiceMs?.ToString("F1") ?? "off"} ms (server-only).");
        });
    }

    private AcceleratorMode SelectedBackend => BackendCombo.SelectedIndex switch
    {
        1 => AcceleratorMode.AutoVulkan,
        2 => AcceleratorMode.Cpu,
        _ => AcceleratorMode.IntelGpu
    };

    private VisionModel SelectedModel => ModelCombo.SelectedIndex == 1
        ? VisionModel.SmolVlm1_500M
        : VisionModel.SmolVlm2_500M;

    private async Task ToggleAiAsync()
    {
        if (_server.IsRunning)
        {
            StopAi();
            return;
        }
        await StartAiAsync();
    }

    private async Task<bool> StartAiAsync()
    {
        StartAiButton.IsEnabled = false;
        ModelCombo.IsEnabled = false;
        BackendCombo.IsEnabled = false;
        AiProgress.IsActive = true;
        AiStatusText.Text = "Starting local model...";
        SetStatus("Loading the portable SmolVLM model.");
        try
        {
            ServerStartupResult result = await _server.StartAsync(
                SelectedBackend, SelectedModel, _windowCts.Token);
            _client?.Dispose();
            _client = new SmolVlmClient(_server.ApiBaseUrl);
            StartAiButton.Content = "Stop AI";
            AiStatusText.Text = $"{result.Model} • {result.ActualBackend} • {result.Device}";
            SetStatus("SmolVLM is ready.");
            return true;
        }
        catch (Exception ex)
        {
            AiStatusText.Text = "Startup failed";
            SetStatus(ex.Message);
            await ShowErrorAsync("SmolVLM startup failed", ex.Message);
            return false;
        }
        finally
        {
            AiProgress.IsActive = false;
            StartAiButton.IsEnabled = true;
            ModelCombo.IsEnabled = !_server.IsRunning;
            BackendCombo.IsEnabled = !_server.IsRunning;
        }
    }

    private void StopAi()
    {
        _client?.Dispose();
        _client = null;
        _server.Stop();
        StartAiButton.Content = "Start AI";
        AiStatusText.Text = "AI stopped";
        ModelCombo.IsEnabled = true;
        BackendCombo.IsEnabled = true;
        SetStatus("AI stopped. Choose another model or backend, then start again.");
    }

    private async Task<bool> EnsureAiAsync() =>
        _server.IsRunning && _client != null || await StartAiAsync();

    private async Task LoadImageAsync()
    {
        if (!await EnsureAiAsync()) return;
        var picker = new FileOpenPicker();
        picker.FileTypeFilter.Add(".jpg");
        picker.FileTypeFilter.Add(".jpeg");
        picker.FileTypeFilter.Add(".png");
        picker.FileTypeFilter.Add(".bmp");
        InitializeWithWindow.Initialize(picker, WindowNative.GetWindowHandle(this));
        Windows.Storage.StorageFile? file = await picker.PickSingleFileAsync();
        if (file == null) return;

        try
        {
            byte[] jpeg = ConvertImageToJpeg(file.Path, 960);
            await ShowJpegAsync(jpeg, "Image");
            await AnalyzeFrameAsync(jpeg, "Image", force: true);
        }
        catch (Exception ex) { await ShowErrorAsync("Image error", ex.Message); }
    }

    private async Task ToggleCameraAsync()
    {
        if (_cameraTask is { IsCompleted: false })
        {
            await StopCameraAsync();
            return;
        }
        if (!await EnsureAiAsync()) return;
        StopEsp32();

        try
        {
            int index = Math.Clamp((int)CameraNumberBox.Value, 0, 9);
            var camera = new VideoCapture(index, VideoCaptureAPIs.DSHOW);
            if (!camera.IsOpened())
            {
                camera.Dispose();
                camera = new VideoCapture(index, VideoCaptureAPIs.MSMF);
            }
            if (!camera.IsOpened())
                throw new InvalidOperationException($"Camera {index} could not be opened.");

            camera.FrameWidth = 640;
            camera.FrameHeight = 480;
            camera.Fps = 15;
            _cameraCts = CancellationTokenSource.CreateLinkedTokenSource(_windowCts.Token);
            _cameraTask = Task.Run(() => CameraLoopAsync(camera, _cameraCts.Token));
            CameraButton.Content = "Stop webcam";
            SourceBadgeText.Text = $"Webcam {index}";
            SetStatus($"Webcam {index} started.");
        }
        catch (Exception ex)
        {
            await StopCameraAsync();
            await ShowErrorAsync("Webcam error", ex.Message);
        }
    }

    private async Task CameraLoopAsync(VideoCapture camera, CancellationToken token)
    {
        using (camera)
        using (var frame = new Mat())
        {
            while (!token.IsCancellationRequested)
            {
                if (!camera.Read(frame) || frame.Empty())
                {
                    await Task.Delay(100, token);
                    continue;
                }
                Cv2.ImEncode(".jpg", frame, out byte[] jpeg,
                    [new ImageEncodingParam(ImwriteFlags.JpegQuality, 72)]);
                QueuePreview(jpeg, "Webcam");
                TryAnalyzeFrame(jpeg, "Webcam");
                await Task.Delay(35, token);
            }
        }
    }

    private async Task StopCameraAsync()
    {
        _cameraCts?.Cancel();
        if (_cameraTask != null)
        {
            try { await _cameraTask.WaitAsync(TimeSpan.FromSeconds(2)); } catch { }
        }
        _cameraCts?.Dispose();
        _cameraCts = null;
        _cameraTask = null;
        CameraButton.Content = "Start webcam";
        SourceBadgeText.Text = "No source";
        SetStatus("Webcam stopped.");
    }

    private async Task ToggleEsp32Async()
    {
        if (_streamClient?.IsConnected == true)
        {
            StopEsp32();
            return;
        }
        if (!await EnsureAiAsync()) return;
        await StopCameraAsync();
        string address = Esp32AddressBox.Text.Trim();
        if (string.IsNullOrWhiteSpace(address))
        {
            await ShowErrorAsync("ESP32 stream", "Enter an ESP32 MAC address or IP address.");
            return;
        }

        _streamClient = new StreamClient();
        _streamClient.FrameReceived += OnEsp32Frame;
        _streamClient.StatusChanged += status => Dispatch(() => SetStatus("ESP32: " + status));
        Esp32Button.IsEnabled = false;
        try
        {
            int port = Math.Clamp((int)Esp32PortBox.Value, 1, 65535);
            if (System.Net.IPAddress.TryParse(address, out _))
                await _streamClient.ConnectAsync(address, port);
            else
                await _streamClient.ConnectByMacAsync(address, port);
            Esp32Button.Content = "Disconnect ESP32";
            SourceBadgeText.Text = "ESP32 stream";
            string host = _streamClient.ConnectedHost
                ?? throw new InvalidOperationException("The ESP32 host could not be resolved.");
            await ConnectLidarAsync(host);
            if (Esp32AudioToggle.IsOn && _audioClient?.IsConnected != true)
                await ConnectEsp32AudioAsync(host);
        }
        catch (Exception ex)
        {
            StopEsp32();
            await ShowErrorAsync("ESP32 connection", ex.Message);
        }
        finally { Esp32Button.IsEnabled = true; }
    }

    private void OnEsp32Frame(byte[] jpeg)
    {
        _latestEsp32Frame = jpeg;
        long now = Environment.TickCount64;
        long previous = Interlocked.Read(ref _lastEsp32PreviewAt);
        if (now - previous >= 50 &&
            Interlocked.CompareExchange(ref _lastEsp32PreviewAt, now, previous) == previous)
            QueuePreview(jpeg, "ESP32");
        if (AutoFlashlightToggle.IsOn &&
            now - Interlocked.Read(ref _lastBrightnessCheckAt) >= 500 &&
            Interlocked.CompareExchange(ref _brightnessCheckBusy, 1, 0) == 0)
        {
            Interlocked.Exchange(ref _lastBrightnessCheckAt, now);
            _ = Task.Run(async () =>
            {
                try { await EvaluateAutoFlashlightAsync(jpeg); }
                finally { Interlocked.Exchange(ref _brightnessCheckBusy, 0); }
            });
        }
        TryAnalyzeFrame(jpeg, "ESP32");
    }

    private void StopEsp32()
    {
        StopLidar();
        _streamClient?.Dispose();
        _streamClient = null;
        Dispatch(() =>
        {
            Esp32Button.Content = "Connect ESP32";
            Esp32Button.IsEnabled = true;
            SourceBadgeText.Text = "No source";
        });
    }

    private async Task ConnectLidarAsync(string host)
    {
        StopLidar();
        _lidarClient = new Esp32LidarClient();
        _lidarClient.ReadingReceived += OnLidarReading;
        _lidarClient.FlashlightStateReceived += OnFlashlightStateReceived;
        _lidarClient.LocalObstacleReceived += OnLocalObstacleReceived;
        _lidarClient.StatusChanged += OnLidarStatus;
        try
        {
            await _lidarClient.ConnectAsync(host, _windowCts.Token);
            await _lidarClient.SetFlashlightAsync(_flashlightOn && AutoFlashlightToggle.IsOn);
        }
        catch (Exception ex)
        {
            StopLidar();
            Dispatch(() =>
            {
                LidarStatusText.Text = "Unavailable";
                LidarDetailsText.Text = ex.Message;
            });
        }
    }

    private void OnLocalObstacleReceived(ushort distanceCm)
    {
        Volatile.Write(ref _lastObstacleTick, Stopwatch.GetTimestamp());
        _bot?.Hazard("obstacle_close", distanceCm > 0 ? distanceCm : null);
    }

    private void OnLidarReading(LidarReading reading)
    {
        Volatile.Write(ref _latestLidarDistanceCm, reading.IsValid ? reading.DistanceCm : 0);
        _bot?.Heartbeat();   // the LiDAR link is up: tell the alert bot the wearable is alive (posts at most every 5 s)
        Dispatch(() =>
        {
            string primary = reading.IsValid ? FormatLidarDistance(reading.DistanceCm) : "No target";
            LidarDistanceText.Text = primary;
            LidarOverlayText.Text = reading.IsValid ? primary : "--";
            LidarStatusText.Text = reading.IsValid
                ? reading.DistanceCm < 20 ? "TOO CLOSE (<20 cm)"
                : reading.DistanceCm <= _lidarSafeDistanceCm ? "TOO CLOSE" : "Live"
                : "Invalid reading";
            LidarDetailsText.Text = reading.IsValid
                ? $"{reading.DistanceCm} cm  •  {reading.DistanceCm / 100d:F2} m  •  {reading.DistanceCm / 2.54d:F1} in  •  Strength {reading.Strength}" +
                  $"  •  {FormatWalkingSteps(reading.DistanceCm)}  •  {reading.DistanceCm / 30.48d:F1} ft" +
                  (reading.DistanceCm < 20 ? "  •  Below calibrated range" : string.Empty)
                : $"Strength {reading.Strength}  •  {reading.TemperatureC:F1} °C";
        });

        if (reading.IsValid && reading.DistanceCm <= Volatile.Read(ref _lidarSafeDistanceCm))
        {
            Volatile.Write(ref _lastObstacleTick, Stopwatch.GetTimestamp());
            TriggerProximityResponse(reading.DistanceCm);
        }
    }

    private void TriggerProximityResponse(ushort distanceCm)
    {
        long startTick = Stopwatch.GetTimestamp();
        DateTime now = DateTime.UtcNow;
        if (now - _lastProximityAnalysis < TimeSpan.FromSeconds(10)) return;
        _lastProximityAnalysis = now;
        _bot?.Hazard("obstacle_close", distanceCm);   // tell caregivers; never waits, never affects the voice warning below

        string distance = FormatLidarDistance(distanceCm);
        string conversion = $"{distanceCm / 100d:F2} m • {distanceCm / 30.48d:F1} ft • {FormatWalkingSteps(distanceCm)}";
        bool espAudioConnected = _audioClient?.IsConnected == true;
        bool speak = VoiceToggle.IsOn || espAudioConnected;
        if (speak)
            _voice.Announce($"Obstacle ahead, {FormatWalkingSteps(distanceCm)} away. Stop.");
        bool motorRequested = _lidarClient?.IsConnected == true;
        _ = PulseMotorAsync(650, TimeSpan.FromSeconds(2.0));

        long elapsedMs = (long)Stopwatch.GetElapsedTime(startTick).TotalMilliseconds;
        string channel = ResponseSessionLogger.DescribeResponseChannel(VoiceToggle.IsOn, espAudioConnected);
        if (motorRequested) channel += " + Motor (650 ms)";
        ResponseLogEntry logEntry = _responseLog.Record(
            source: "LiDAR safety alert",
            summary: "ACTION: STOP. Camera analysis requested.",
            responseDurationMs: elapsedMs,
            measurementStart: "LiDAR reading received on server",
            measurementEnd: speak ? "safety alert rendered & voice/motor queued" : "safety alert rendered",
            responseChannel: channel,
            category: DetectionCategory.Hazard,
            distanceCm: distanceCm);
        if (espAudioConnected)
        {
            Volatile.Write(ref _pendingPcmLogSeq, logEntry.Sequence);
            Volatile.Write(ref _pendingPcmStartTick, startTick);
        }

        string block = ResponseSessionLogger.FormatEntryBlock(
            logEntry,
            $"Distance: {distanceCm} cm • {conversion}\r\n");
        Dispatch(() =>
        {
            ResultsBox.Text = block + "\r\n" + ResultsBox.Text;
            RefreshSessionMetricsUi();
        });

        byte[]? frame = _latestEsp32Frame;
        if (frame == null || Interlocked.CompareExchange(ref _analysisBusy, 1, 0) != 0) return;

        _lastAnalysis = now;
        _ = AnalyzeFrameCoreAsync(frame, $"ESP32 + LiDAR {distance}", startTick);
    }

    private void OnLidarStatus(string status) => Dispatch(() =>
    {
        LidarStatusText.Text = status.Replace("LiDAR: ", string.Empty);
    });

    private async Task EvaluateAutoFlashlightAsync(byte[] jpeg)
    {
        double brightness;
        try
        {
            using Mat gray = Cv2.ImDecode(jpeg, ImreadModes.Grayscale);
            if (gray.Empty()) return;
            brightness = Cv2.Mean(gray).Val0;
        }
        catch { return; }

        if (!_flashlightOn && brightness < 42.0)
        {
            await SetFlashlightAsync(true, $"Flashlight ON • dark scene ({brightness:F0})");
            return;
        }
        if (_flashlightOn && brightness > 68.0)
        {
            await SetFlashlightAsync(false, $"Flashlight OFF • scene bright ({brightness:F0})");
            return;
        }
        Dispatch(() => FlashlightStatusText.Text = $"{(_flashlightOn ? "ON" : "OFF")} • brightness {brightness:F0}");
    }

    private async Task SetFlashlightAsync(bool enabled, string status)
    {
        _flashlightOn = enabled;
        try
        {
            if (_lidarClient != null)
                await _lidarClient.SetFlashlightAsync(enabled);
        }
        catch { }
        Dispatch(() => FlashlightStatusText.Text = status);
    }

    private void OnFlashlightStateReceived(bool enabled)
    {
        _flashlightOn = enabled;
        Dispatch(() => FlashlightStatusText.Text = enabled ? "ON • automatic" : "OFF • automatic");
    }

    private async Task PulseMotorAsync(int milliseconds, TimeSpan minimumInterval)
    {
        DateTime now = DateTime.UtcNow;
        if (now - _lastMotorPulse < minimumInterval) return;
        _lastMotorPulse = now;
        try
        {
            if (_lidarClient != null)
                await _lidarClient.PulseMotorAsync(milliseconds);
        }
        catch { }
    }

    private void OnStoplightReading(StoplightReading reading)
    {
        long startTick = Stopwatch.GetTimestamp();
        _stoplightConnected = true;
        string previousState = _stoplightState;
        bool wasPresent = _stoplightPresent;
        _stoplightPresent = reading.IsPresent;
        _stoplightState = reading.IsPresent ? reading.State : "ABSENT";
        Volatile.Write(ref _stoplightRemainingSeconds, reading.RemainingSeconds);
        _stoplightAutomatic = reading.IsAutomatic;
        bool changed = wasPresent != reading.IsPresent ||
                       !previousState.Equals(_stoplightState, StringComparison.Ordinal);
        Dispatch(() =>
        {
            StoplightStateText.Text = reading.IsPresent ? reading.State : "NO STOPLIGHT VISIBLE";
            StoplightTimerText.Text = !reading.IsPresent ? "--" :
                reading.IsAutomatic && reading.RemainingSeconds > 0 ? $"{reading.RemainingSeconds} s" :
                reading.State == "OFF" ? "OFF" : "MANUAL";
            StoplightDetailsText.Text = reading.IsPresent
                ? $"{(reading.IsAutomatic ? "Automatic" : "Manual")} • live Wi-Fi response"
                : "Connected • emulator currently absent";
            StoplightRedCircle.Fill = new SolidColorBrush(
                reading.IsPresent && reading.State == "RED"
                    ? ColorHelper.FromArgb(255, 239, 68, 68) : ColorHelper.FromArgb(255, 75, 31, 36));
            StoplightYellowCircle.Fill = new SolidColorBrush(
                reading.IsPresent && reading.State == "YELLOW"
                    ? ColorHelper.FromArgb(255, 250, 204, 21) : ColorHelper.FromArgb(255, 75, 67, 26));
            StoplightGreenCircle.Fill = new SolidColorBrush(
                reading.IsPresent && reading.State == "GREEN"
                    ? ColorHelper.FromArgb(255, 34, 197, 94) : ColorHelper.FromArgb(255, 23, 61, 41));

            if (!changed) return;
            bool espAudioConnected = _audioClient?.IsConnected == true;
            bool speak = VoiceToggle.IsOn || espAudioConnected;
            if (speak)
            {
                string announcement = _stoplightState switch
                {
                    "RED" => "Red light. Moving vehicles may cross. Stop.",
                    "YELLOW" => "Yellow light. Wait.",
                    "GREEN" => "Green light. Go when the crossing and path are clear.",
                    "OFF" => "Stoplight is off.",
                    _ => "Stoplight unavailable. Use caution."
                };
                _voice.Announce(announcement);
            }

            long elapsedMs = (long)Stopwatch.GetElapsedTime(startTick).TotalMilliseconds;
            string channel = ResponseSessionLogger.DescribeResponseChannel(VoiceToggle.IsOn, espAudioConnected);
            ResponseLogEntry logEntry = _responseLog.Record(
                source: "Wi-Fi stoplight",
                summary: $"Signal state: {_stoplightState}",
                responseDurationMs: elapsedMs,
                measurementStart: "stoplight packet received on server",
                measurementEnd: speak ? "signal alert rendered & voice queued" : "signal alert rendered",
                responseChannel: channel,
                stoplightState: _stoplightState);
            if (espAudioConnected)
            {
                Volatile.Write(ref _pendingPcmLogSeq, logEntry.Sequence);
                Volatile.Write(ref _pendingPcmStartTick, startTick);
            }
            ResultsBox.Text = ResponseSessionLogger.FormatEntryBlock(logEntry) + "\r\n" + ResultsBox.Text;
            RefreshSessionMetricsUi();
        });
    }

    private void StopLidar()
    {
        if (_lidarClient != null)
        {
            _lidarClient.ReadingReceived -= OnLidarReading;
            _lidarClient.FlashlightStateReceived -= OnFlashlightStateReceived;
            _lidarClient.LocalObstacleReceived -= OnLocalObstacleReceived;
            _lidarClient.StatusChanged -= OnLidarStatus;
            _lidarClient.Dispose();
            _lidarClient = null;
        }
        Dispatch(() =>
        {
            LidarDistanceText.Text = "-- cm";
            LidarOverlayText.Text = "-- cm";
            LidarStatusText.Text = "Disconnected";
            LidarDetailsText.Text = "Waiting for ESP32";
        });
    }

    private async Task ToggleStoplightAsync()
    {
        if (_stoplightClient?.IsConnected == true)
        {
            StopStoplight();
            return;
        }

        string address = StoplightAddressBox.Text.Trim();
        if (string.IsNullOrWhiteSpace(address))
        {
            await ShowErrorAsync("Wi-Fi stoplight", "Enter the ESP32-C3 MAC address or IP address.");
            return;
        }

        int port = double.IsNaN(StoplightPortBox.Value)
            ? StoplightWifiClient.DefaultPort : Math.Clamp((int)StoplightPortBox.Value, 1, 65535);
        StoplightButton.IsEnabled = false;
        StopStoplight();
        _stoplightClient = new StoplightWifiClient();
        _stoplightClient.ReadingReceived += OnStoplightReading;
        _stoplightClient.StatusChanged += OnStoplightStatus;
        try
        {
            await _stoplightClient.ConnectAsync(address, port, _windowCts.Token);
            StoplightButton.Content = "Disconnect stoplight";
            SavePreferences();
        }
        catch (Exception ex)
        {
            StopStoplight();
            await ShowErrorAsync("Wi-Fi stoplight", ex.Message);
        }
        finally { StoplightButton.IsEnabled = true; }
    }

    private void OnStoplightStatus(string status) => Dispatch(() =>
    {
        StoplightConnectionText.Text = status;
        SetStatus(status);
        if (status.Contains("disconnected", StringComparison.OrdinalIgnoreCase) ||
            status.Contains("waiting", StringComparison.OrdinalIgnoreCase) ||
            status.Contains("no stoplight connection", StringComparison.OrdinalIgnoreCase))
        {
            _stoplightPresent = false;
            _stoplightConnected = false;
            _stoplightState = "ABSENT";
            Volatile.Write(ref _stoplightRemainingSeconds, 0);
            StoplightStateText.Text = "NO STOPLIGHT CONNECTION";
            StoplightTimerText.Text = "--";
            StoplightDetailsText.Text = "No response for 2 seconds";
        }
    });

    private void StopStoplight()
    {
        if (_stoplightClient != null)
        {
            _stoplightClient.ReadingReceived -= OnStoplightReading;
            _stoplightClient.StatusChanged -= OnStoplightStatus;
            _stoplightClient.Dispose();
            _stoplightClient = null;
        }
        _stoplightPresent = false;
        _stoplightConnected = false;
        _stoplightState = "ABSENT";
        Volatile.Write(ref _stoplightRemainingSeconds, 0);
        _stoplightAutomatic = false;
        Dispatch(() =>
        {
            StoplightButton.Content = "Connect stoplight";
            StoplightConnectionText.Text = "Disconnected";
            StoplightStateText.Text = "NO STOPLIGHT CONNECTION";
            StoplightTimerText.Text = "--";
            StoplightDetailsText.Text = "Not connected";
            StoplightRedCircle.Fill = new SolidColorBrush(ColorHelper.FromArgb(255, 75, 31, 36));
            StoplightYellowCircle.Fill = new SolidColorBrush(ColorHelper.FromArgb(255, 75, 67, 26));
            StoplightGreenCircle.Fill = new SolidColorBrush(ColorHelper.FromArgb(255, 23, 61, 41));
        });
    }

    private async Task ToggleEsp32AudioAsync()
    {
        if (_changingAudioToggle) return;
        Esp32AudioToggle.IsEnabled = false;
        try
        {
            if (!Esp32AudioToggle.IsOn)
            {
                StopEsp32Audio();
                SetStatus("ESP32 audio disabled.");
                return;
            }

            string address = Esp32AddressBox.Text.Trim();
            if (string.IsNullOrWhiteSpace(address))
                throw new InvalidOperationException("Enter an ESP32 MAC address or IP address first.");

            string host = System.Net.IPAddress.TryParse(address, out _)
                ? address
                : await StreamClient.ResolveHostByMacAsync(address, statusChanged: OnAudioStatus);

            await ConnectEsp32AudioAsync(host);
        }
        catch (Exception ex)
        {
            StopEsp32Audio();
            _changingAudioToggle = true;
            Esp32AudioToggle.IsOn = false;
            _changingAudioToggle = false;
            await ShowErrorAsync("ESP32 audio", ex.Message);
        }
        finally
        {
            Esp32AudioToggle.IsEnabled = true;
        }
    }

    private async Task ConnectEsp32AudioAsync(string host)
    {
        StopEsp32Audio();
        _audioClient = new Esp32AudioClient();
        _audioClient.VolumePercent = Math.Clamp((int)Math.Round(Esp32VolumeSlider.Value), 25, 200);
        _audioClient.StatusChanged += OnAudioStatus;
        await _audioClient.ConnectAsync(host, _windowCts.Token);
        SetStatus("ESP32 audio enabled. Voice announcements will play on the badge independently of Windows voice.");
    }

    private void OnVoicePcmReady(byte[] pcm)
    {
        Esp32AudioClient? audioClient = _audioClient;
        if (audioClient?.IsConnected == true)
        {
            _ = audioClient.SendPcmAsync(pcm);
            int seq = Interlocked.Exchange(ref _pendingPcmLogSeq, 0);
            long startTick = Volatile.Read(ref _pendingPcmStartTick);
            if (seq > 0 && startTick > 0)
            {
                long pcmMs = (long)Stopwatch.GetElapsedTime(startTick).TotalMilliseconds;
                _responseLog.AttachFirstPcmSent(seq, pcmMs);
            }
        }
    }

    private void OnAudioStatus(string status)
    {
        Dispatch(() =>
        {
            SetStatus(status);
            if (!status.StartsWith("Audio error:", StringComparison.OrdinalIgnoreCase)) return;

            StopEsp32Audio();
            _changingAudioToggle = true;
            Esp32AudioToggle.IsOn = false;
            _changingAudioToggle = false;
        });
    }

    private void StopEsp32Audio()
    {
        if (_audioClient == null) return;
        _audioClient.StatusChanged -= OnAudioStatus;
        _audioClient.Dispose();
        _audioClient = null;
    }

    private void TryAnalyzeFrame(byte[] jpeg, string source)
    {
        if (_client == null || !_server.IsRunning) return;
        if (DateTime.UtcNow - _lastAnalysis < TimeSpan.FromSeconds(_analysisIntervalSeconds)) return;
        if (Interlocked.CompareExchange(ref _analysisBusy, 1, 0) != 0) return;
        _lastAnalysis = DateTime.UtcNow;
        _ = AnalyzeFrameCoreAsync(jpeg, source, Stopwatch.GetTimestamp());
    }

    private Task AnalyzeFrameAsync(byte[] jpeg, string source, bool force)
    {
        if (!force)
        {
            TryAnalyzeFrame(jpeg, source);
            return Task.CompletedTask;
        }
        if (Interlocked.CompareExchange(ref _analysisBusy, 1, 0) != 0)
            return Task.CompletedTask;
        _lastAnalysis = DateTime.UtcNow;
        return AnalyzeFrameCoreAsync(jpeg, source, Stopwatch.GetTimestamp());
    }

    private async Task AnalyzeFrameCoreAsync(byte[] jpeg, string source, long frameReceivedTick = 0)
    {
        long startTick = frameReceivedTick > 0 ? frameReceivedTick : Stopwatch.GetTimestamp();
        try
        {
            SmolVlmClient? client = _client;
            if (client == null) return;
            Dispatch(() => SetStatus($"Analyzing {source.ToLowerInvariant()} frame..."));
            byte[] analysisJpeg = PrepareAnalysisJpeg(jpeg, 960);
            string instruction = _guardrailsEnabled
                ? NavigationGuardrails.Apply(_promptText, _guardrailsPolicy)
                : NavigationGuardrails.ApplyVerdictRequirement(_promptText);
            int stoplightSeconds = Volatile.Read(ref _stoplightRemainingSeconds);
            string stoplightRule = _stoplightState switch
            {
                "RED" => "RED means the user must STOP because crossing vehicles may be moving.",
                "YELLOW" => "YELLOW means the user must WAIT.",
                "GREEN" => "GREEN is the GO phase, but CONTINUE only when the camera also shows a clear crossing with no approaching vehicle or obstruction.",
                _ => "Do not infer permission to cross."
            };
            string stoplightContext = _stoplightPresent
                ? $"\nVERIFIED EXTERNAL WI-FI STOPLIGHT: {_stoplightState}, " +
                  $"{(_stoplightAutomatic ? stoplightSeconds + " seconds remaining" : "manual mode")}. " +
                  $"Report this state as the emulator's current signal. {stoplightRule}"
                : _stoplightConnected
                    ? "\nEXTERNAL WI-FI STOPLIGHT: CONNECTED BUT EMULATOR CURRENTLY ABSENT. Do not claim a visible stoplight state."
                    : "\nEXTERNAL WI-FI STOPLIGHT: NOT CONNECTED. Do not claim a verified signal state; network absence does not prove that no physical stoplight exists.";
            instruction += stoplightContext;
            string? imageProblem = DetectImageQualityProblem(analysisJpeg);
            if (imageProblem != null)
                instruction += $"\nIMAGE QUALITY WARNING: {imageProblem}. Analyze what remains visible, use cautious language, and do not invent details.";
            long aiStartTick = Stopwatch.GetTimestamp();
            string rawResult = await client.AnalyzeJpegAsync(analysisJpeg, instruction, _windowCts.Token);
            if (NavigationGuardrails.NeedsConciseRetry(rawResult))
            {
                Dispatch(() => SetStatus("The response was unreliable; retrying a concise scene check..."));
                rawResult = await client.AnalyzeJpegAsync(analysisJpeg,
                    NavigationGuardrails.ApplyConciseRetry(_promptText) + stoplightContext, _windowCts.Token);
            }
            long aiElapsedMs = (long)Stopwatch.GetElapsedTime(aiStartTick).TotalMilliseconds;
            string result = NavigationGuardrails.NormalizeConciseResponse(rawResult);
            if (_stoplightPresent && _stoplightState == "RED")
                result = "NOT SAFE TO CONTINUE. PATH: red light; crossing vehicles may be moving. ACTION: STOP.";
            else if (_stoplightPresent && _stoplightState == "YELLOW")
                result = "NOT SAFE TO CONTINUE. PATH: yellow light; signal is changing. ACTION: WAIT.";
            bool hazardMotorTriggered = result.Contains("NOT SAFE TO CONTINUE", StringComparison.OrdinalIgnoreCase);
            if (hazardMotorTriggered)
                _ = PulseMotorAsync(350, TimeSpan.FromSeconds(4.0));
            long totalServerMs = (long)Stopwatch.GetElapsedTime(startTick).TotalMilliseconds;
            Dispatch(() =>
            {
                int lidarCm = Volatile.Read(ref _latestLidarDistanceCm);
                bool isEsp32 = source.StartsWith("ESP32", StringComparison.Ordinal);
                string lidarResponse = isEsp32 && lidarCm > 0
                    ? $"LiDAR: {lidarCm} cm • {lidarCm / 100d:F2} m • {lidarCm / 30.48d:F1} ft • {FormatWalkingSteps(lidarCm)}\r\n"
                    : string.Empty;
                string stoplightResponse = isEsp32
                    ? $"Wi-Fi stoplight: {(_stoplightPresent
                        ? _stoplightState + (_stoplightAutomatic ? $" • {Volatile.Read(ref _stoplightRemainingSeconds)} s remaining" : " • manual") + " (verified Wi-Fi)"
                        : _stoplightConnected ? "NO STOPLIGHT VISIBLE" : "NO STOPLIGHT CONNECTION")}\r\n"
                    : string.Empty;

                bool espAudioConnected = _audioClient?.IsConnected == true;
                bool speak = VoiceToggle.IsOn || espAudioConnected;
                if (speak)
                {
                    string spoken = NavigationGuardrails.BuildHazardVoiceAlert(result, isEsp32 ? lidarCm : 0);
                    _voice.Announce(spoken);
                }

                string channel = ResponseSessionLogger.DescribeResponseChannel(VoiceToggle.IsOn, espAudioConnected);
                if (hazardMotorTriggered && _lidarClient?.IsConnected == true)
                    channel += " + Motor (350 ms)";
                ResponseLogEntry logEntry = _responseLog.Record(
                    source: source,
                    summary: result,
                    responseDurationMs: totalServerMs,
                    measurementStart: "frame received on server",
                    measurementEnd: speak ? "AI verdict rendered & voice queued" : "AI verdict rendered",
                    responseChannel: channel,
                    aiInferenceMs: aiElapsedMs,
                    distanceCm: isEsp32 && lidarCm > 0 ? lidarCm : null,
                    stoplightState: _stoplightPresent ? _stoplightState : null);
                if (espAudioConnected)
                {
                    Volatile.Write(ref _pendingPcmLogSeq, logEntry.Sequence);
                    Volatile.Write(ref _pendingPcmStartTick, startTick);
                }

                ResultsBox.Text = ResponseSessionLogger.FormatEntryBlock(
                    logEntry,
                    lidarResponse + stoplightResponse) + "\r\n" + ResultsBox.Text;
                RefreshSessionMetricsUi();
                SetStatus($"{source} analyzed in {totalServerMs} ms (server-only).");
            });
        }
        catch (OperationCanceledException) { }
        catch (Exception ex) { Dispatch(() => SetStatus("Analysis error: " + ex.Message)); }
        finally { Interlocked.Exchange(ref _analysisBusy, 0); }
    }

    private void QueuePreview(byte[] jpeg, string source)
    {
        if (Interlocked.CompareExchange(ref _previewQueued, 1, 0) != 0) return;
        Dispatch(async () =>
        {
            try { await ShowJpegAsync(jpeg, source); }
            finally { Interlocked.Exchange(ref _previewQueued, 0); }
        });
    }

    private async Task ShowJpegAsync(byte[] jpeg, string source)
    {
        using var stream = new InMemoryRandomAccessStream();
        using (var writer = new DataWriter(stream))
        {
            writer.WriteBytes(jpeg);
            await writer.StoreAsync();
            writer.DetachStream();
        }
        stream.Seek(0);
        var image = new BitmapImage();
        await image.SetSourceAsync(stream);
        PreviewImage.Source = image;
        SourceBadgeText.Text = source;
    }

    private static byte[] ConvertImageToJpeg(string path, int maxDimension)
    {
        using var original = Cv2.ImRead(path, ImreadModes.Color);
        if (original.Empty())
            throw new InvalidOperationException("The selected image could not be decoded.");
        double scale = Math.Min(1d, (double)maxDimension / Math.Max(original.Width, original.Height));
        using var resized = new Mat();
        Cv2.Resize(original, resized, new OpenCvSharp.Size(
            Math.Max(1, (int)Math.Round(original.Width * scale)),
            Math.Max(1, (int)Math.Round(original.Height * scale))),
            interpolation: InterpolationFlags.Area);
        Cv2.ImEncode(".jpg", resized, out byte[] jpeg,
            [new ImageEncodingParam(ImwriteFlags.JpegQuality, 85)]);
        return jpeg;
    }

    private static byte[] PrepareAnalysisJpeg(byte[] jpeg, int maxDimension)
    {
        using Mat original = Cv2.ImDecode(jpeg, ImreadModes.Color);
        if (original.Empty() || Math.Max(original.Width, original.Height) <= maxDimension)
            return jpeg;
        double scale = (double)maxDimension / Math.Max(original.Width, original.Height);
        using var resized = new Mat();
        Cv2.Resize(original, resized, new OpenCvSharp.Size(
            Math.Max(1, (int)Math.Round(original.Width * scale)),
            Math.Max(1, (int)Math.Round(original.Height * scale))),
            interpolation: InterpolationFlags.Area);
        Cv2.ImEncode(".jpg", resized, out byte[] output,
            [new ImageEncodingParam(ImwriteFlags.JpegQuality, 78)]);
        return output;
    }

    private static string? DetectImageQualityProblem(byte[] jpeg)
    {
        try
        {
            using Mat gray = Cv2.ImDecode(jpeg, ImreadModes.Grayscale);
            if (gray.Empty()) return "the camera frame could not be decoded";
            if (Cv2.Mean(gray).Val0 < 28) return "the camera scene is too dark to verify";

            using var resized = new Mat();
            double scale = Math.Min(1d, 320d / gray.Width);
            Cv2.Resize(gray, resized, new OpenCvSharp.Size(
                Math.Max(1, (int)Math.Round(gray.Width * scale)),
                Math.Max(1, (int)Math.Round(gray.Height * scale))),
                interpolation: InterpolationFlags.Area);
            using var laplacian = new Mat();
            Cv2.Laplacian(resized, laplacian, MatType.CV_64F);
            Cv2.MeanStdDev(laplacian, out _, out Scalar deviation);
            if (deviation.Val0 * deviation.Val0 < 35)
                return "the camera image is blurred";
        }
        catch { return "the camera image quality could not be verified"; }
        return null;
    }

    private async Task ShowErrorAsync(string title, string message)
    {
        var dialog = new ContentDialog
        {
            XamlRoot = Content.XamlRoot,
            Title = title,
            Content = message,
            CloseButtonText = "OK"
        };
        await dialog.ShowAsync();
    }

    private void Dispatch(Action action)
    {
        if (!DispatcherQueue.HasThreadAccess)
            DispatcherQueue.TryEnqueue(() => action());
        else action();
    }

    private void SetStatus(string status) => StatusText.Text = status;

    private void LoadPreferences()
    {
        UserPreferences preferences = UserPreferences.Load();
        ModelCombo.SelectedIndex = Math.Clamp(preferences.ModelIndex, 0, 1);
        BackendCombo.SelectedIndex = Math.Clamp(preferences.BackendIndex, 0, 2);
        CameraNumberBox.Value = Math.Clamp(preferences.CameraIndex, 0, 9);
        VoiceToggle.IsOn = preferences.WindowsVoiceEnabled;
        _voice.Enabled = preferences.WindowsVoiceEnabled;
        _analysisIntervalSeconds = Math.Clamp(preferences.AnalysisIntervalSeconds, 1, 30);
        IntervalNumberBox.Value = _analysisIntervalSeconds;
        Esp32AddressBox.Text = preferences.Esp32Address;
        Esp32PortBox.Value = Math.Clamp(preferences.Esp32Port, 1, 65535);
        StoplightAddressBox.Text = preferences.StoplightAddress;
        StoplightPortBox.Value = Math.Clamp(preferences.StoplightPort, 1, 65535);
        Esp32AudioToggle.IsOn = preferences.Esp32AudioEnabled;
        AutoFlashlightToggle.IsOn = preferences.AutoFlashlightEnabled;
        int audioVolume = Math.Clamp(preferences.Esp32AudioVolumePercent, 25, 200);
        Esp32VolumeSlider.Value = audioVolume;
        Esp32VolumeText.Text = $"{audioVolume}%";
        GuardrailsToggle.IsOn = preferences.GuardrailsEnabled;
        _guardrailsEnabled = preferences.GuardrailsEnabled;
        _promptText = string.IsNullOrWhiteSpace(preferences.ScenePrompt)
            ? "Guide the user through the visible path. Prioritize immediate obstructions, hazards, people, and vehicles."
            : preferences.ScenePrompt;
        PromptBox.Text = _promptText;
        _guardrailsPolicy = preferences.GuardrailsVersion < 2 ||
                            string.IsNullOrWhiteSpace(preferences.GuardrailsPolicy) ||
                            !preferences.GuardrailsPolicy.Contains("GUARDRAIL VERSION 2", StringComparison.Ordinal)
            ? NavigationGuardrails.DefaultEditablePolicy
            : preferences.GuardrailsPolicy;
        _lidarSafeDistanceCm = Math.Clamp(preferences.LidarSafeDistanceCm, 20, 900);
        _lidarUnit = preferences.LidarUnit is "m" or "in" ? preferences.LidarUnit : "cm";
        LidarUnitCombo.SelectedIndex = _lidarUnit switch { "m" => 1, "in" => 2, _ => 0 };
        LidarSafeDistanceUnitText.Text = _lidarUnit;
        ConfigureLidarDistanceBox();
    }

    private async Task EditGuardrailsAsync()
    {
        var editor = new TextBox
        {
            Text = _guardrailsPolicy,
            AcceptsReturn = true,
            TextWrapping = TextWrapping.Wrap,
            MinWidth = 700,
            MinHeight = 390,
            MaxHeight = 500,
            FontFamily = new FontFamily("Consolas"),
            FontSize = 13,
            Header = "Editable navigation policy",
            PlaceholderText = "Enter navigation safety instructions..."
        };
        ScrollViewer.SetVerticalScrollBarVisibility(editor, ScrollBarVisibility.Auto);

        var content = new StackPanel { Spacing = 10 };
        content.Children.Add(new TextBlock
        {
            Text = "These instructions are sent to the vision model whenever guardrails are enabled. " +
                   "The required SAFE/NOT SAFE and ACTION response format remains enforced by the app.",
            TextWrapping = TextWrapping.Wrap,
            MaxWidth = 700
        });
        content.Children.Add(editor);

        var dialog = new ContentDialog
        {
            XamlRoot = Content.XamlRoot,
            Title = "Navigation safety guardrails",
            Content = content,
            PrimaryButtonText = "Save",
            SecondaryButtonText = "Restore defaults",
            CloseButtonText = "Cancel",
            DefaultButton = ContentDialogButton.Primary,
            MinWidth = 760
        };

        ContentDialogResult result = await dialog.ShowAsync();
        if (result == ContentDialogResult.Primary)
        {
            _guardrailsPolicy = string.IsNullOrWhiteSpace(editor.Text)
                ? NavigationGuardrails.DefaultEditablePolicy
                : editor.Text.Trim();
            SavePreferences();
            SetStatus("Navigation guardrails updated and saved.");
        }
        else if (result == ContentDialogResult.Secondary)
        {
            _guardrailsPolicy = NavigationGuardrails.DefaultEditablePolicy;
            SavePreferences();
            SetStatus("Default navigation guardrails restored and saved.");
        }
    }

    private void ChangeLidarUnit()
    {
        if (_changingLidarSettings || LidarUnitCombo.SelectedItem is not ComboBoxItem item) return;
        _changingLidarSettings = true;
        _lidarUnit = item.Tag?.ToString() ?? "cm";
        LidarSafeDistanceUnitText.Text = _lidarUnit;
        ConfigureLidarDistanceBox();
        _changingLidarSettings = false;
        SavePreferences();
    }

    private void ConfigureLidarDistanceBox()
    {
        LidarSafeDistanceBox.Minimum = _lidarUnit switch { "m" => 0.2, "in" => 8, _ => 20 };
        LidarSafeDistanceBox.Maximum = _lidarUnit switch { "m" => 9, "in" => 354, _ => 900 };
        LidarSafeDistanceBox.SmallChange = _lidarUnit switch { "m" => 0.1, "in" => 1, _ => 10 };
        LidarSafeDistanceBox.Value = CentimetersToSelectedUnit(_lidarSafeDistanceCm);
    }

    private void ChangeLidarSafeDistance()
    {
        if (_changingLidarSettings || double.IsNaN(LidarSafeDistanceBox.Value)) return;
        int centimeters = _lidarUnit switch
        {
            "m" => (int)Math.Round(LidarSafeDistanceBox.Value * 100),
            "in" => (int)Math.Round(LidarSafeDistanceBox.Value * 2.54),
            _ => (int)Math.Round(LidarSafeDistanceBox.Value)
        };
        Volatile.Write(ref _lidarSafeDistanceCm, Math.Clamp(centimeters, 20, 900));
        SavePreferences();
    }

    private double CentimetersToSelectedUnit(int centimeters) => _lidarUnit switch
    {
        "m" => Math.Round(centimeters / 100d, 2),
        "in" => Math.Round(centimeters / 2.54d, 1),
        _ => centimeters
    };

    private string FormatLidarDistance(int centimeters) => _lidarUnit switch
    {
        "m" => $"{centimeters / 100d:F2} m",
        "in" => $"{centimeters / 2.54d:F1} in",
        _ => $"{centimeters} cm"
    };

    private static string FormatWalkingSteps(int centimeters)
    {
        int minimum = Math.Max(1, (int)Math.Ceiling(centimeters / 80d));
        int maximum = Math.Max(minimum, (int)Math.Ceiling(centimeters / 70d));
        return minimum == maximum ? $"about {minimum} step{(minimum == 1 ? "" : "s")}" :
            $"about {minimum} to {maximum} steps";
    }

    private void SavePreferences()
    {
        int cameraIndex = double.IsNaN(CameraNumberBox.Value)
            ? 0 : Math.Clamp((int)CameraNumberBox.Value, 0, 9);
        int interval = double.IsNaN(IntervalNumberBox.Value)
            ? 3 : Math.Clamp((int)IntervalNumberBox.Value, 1, 30);
        int esp32Port = double.IsNaN(Esp32PortBox.Value)
            ? 9999 : Math.Clamp((int)Esp32PortBox.Value, 1, 65535);
        int stoplightPort = double.IsNaN(StoplightPortBox.Value)
            ? StoplightWifiClient.DefaultPort : Math.Clamp((int)StoplightPortBox.Value, 1, 65535);

        new UserPreferences(
            ModelIndex: Math.Clamp(ModelCombo.SelectedIndex, 0, 1),
            BackendIndex: Math.Clamp(BackendCombo.SelectedIndex, 0, 2),
            CameraIndex: cameraIndex,
            WindowsVoiceEnabled: VoiceToggle.IsOn,
            AnalysisIntervalSeconds: interval,
            Esp32Address: Esp32AddressBox.Text.Trim(),
            Esp32Port: esp32Port,
            StoplightAddress: StoplightAddressBox.Text.Trim(),
            StoplightPort: stoplightPort,
            Esp32AudioEnabled: Esp32AudioToggle.IsOn,
            Esp32AudioVolumePercent: Math.Clamp((int)Math.Round(Esp32VolumeSlider.Value), 25, 200),
            AutoFlashlightEnabled: AutoFlashlightToggle.IsOn,
            GuardrailsEnabled: GuardrailsToggle.IsOn,
            ScenePrompt: PromptBox.Text,
            LidarSafeDistanceCm: _lidarSafeDistanceCm,
            LidarUnit: _lidarUnit,
            GuardrailsPolicy: _guardrailsPolicy,
            GuardrailsVersion: 2).Save();
    }

    private void RefreshSessionMetricsUi()
    {
        ResponseSessionSummary summary = _responseLog.GetSummary();
        string uptime = ResponseSessionLogger.FormatUptime(summary.SessionUptime);
        string eventWord = summary.TotalEvents == 1 ? "event" : "events";
        SessionUptimeText.Text = $"Session uptime {uptime}  •  {summary.TotalEvents} {eventWord}";
        SessionMetricsText.Text = ResponseSessionLogger.FormatMetricsSummary(summary);
    }

    private async Task ExportResponseLogCsvAsync()
    {
        try
        {
            var picker = new FileSavePicker
            {
                SuggestedFileName = $"pathguide-response-log-{DateTime.Now:yyyyMMdd-HHmmss}"
            };
            picker.FileTypeChoices.Add("CSV file", [".csv"]);
            InitializeWithWindow.Initialize(picker, WindowNative.GetWindowHandle(this));
            Windows.Storage.StorageFile? file = await picker.PickSaveFileAsync();
            if (file == null) return;
            await File.WriteAllTextAsync(file.Path, _responseLog.ExportCsv());
            SetStatus($"Response log exported to {Path.GetFileName(file.Path)}.");
        }
        catch (Exception ex)
        {
            await ShowErrorAsync("Export response log", ex.Message);
        }
    }

    private void Shutdown()
    {
        _uptimeTimer?.Stop();
        _windowCts.Cancel();
        _cameraCts?.Cancel();
        _voice.PcmReady -= OnVoicePcmReady;
        StopEsp32Audio();
        StopStoplight();
        StopEsp32();
        _client?.Dispose();
        _server.Dispose();
        _voice.Dispose();
        _noiseRelay?.Dispose();
        _bot?.Dispose();
        _windowCts.Dispose();
    }
}
