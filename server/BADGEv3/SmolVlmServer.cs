using System;
using System.Diagnostics;
using System.IO;
using System.Net.Http;
using System.Threading;
using System.Threading.Tasks;

namespace BADGEv3;

internal enum AcceleratorMode
{
    IntelGpu,
    AutoVulkan,
    Cpu
}

internal enum VisionModel
{
    SmolVlm2_500M,
    SmolVlm1_500M
}

internal sealed record ServerStartupResult(string ActualBackend, string Device, string Model);

internal sealed class SmolVlmServer : IDisposable
{
    private const int Port = 8085;

    private Process? _process;
    private ServerStartupResult? _currentStartup;
    private readonly HttpClient _healthClient = new()
    {
        Timeout = TimeSpan.FromSeconds(2.0)
    };

    public string ApiBaseUrl => $"http://127.0.0.1:{Port}/";

    public bool IsRunning => _process is { HasExited: false };

    public event Action<string>? StatusChanged;

    public async Task<ServerStartupResult> StartAsync(
        AcceleratorMode requestedMode,
        VisionModel requestedModel,
        CancellationToken cancellationToken)
    {
        if (IsRunning && _currentStartup != null)
        {
            return _currentStartup;
        }

        string root = AppContext.BaseDirectory;
        string executable = Path.Combine(root, "Runtime", "llama.cpp-vulkan", "llama-server.exe");
        (string modelFile, string projectorFile, string modelLabel) = requestedModel == VisionModel.SmolVlm1_500M
            ? ("SmolVLM-500M-Instruct-Q8_0.gguf", "mmproj-SmolVLM-500M-Instruct-Q8_0.gguf", "SmolVLM 500M (legacy)")
            : ("SmolVLM2-500M-Video-Instruct-Q8_0.gguf", "mmproj-SmolVLM2-500M-Video-Instruct-Q8_0.gguf", "SmolVLM2 500M");

        string model = Path.Combine(root, "Models", modelFile);
        string projector = Path.Combine(root, "Models", projectorFile);
        RequireFile(executable, "llama.cpp runtime");
        RequireFile(model, "SmolVLM model");
        RequireFile(projector, "SmolVLM vision projector");

        string? device = null;
        AcceleratorMode actualMode = requestedMode;
        if (requestedMode == AcceleratorMode.IntelGpu)
        {
            device = FindVulkanDevice(executable, "Intel");
            if (device == null)
            {
                actualMode = AcceleratorMode.Cpu;
                StatusChanged?.Invoke("Intel Vulkan device not found; using CPU fallback.");
            }
        }

        var startInfo = new ProcessStartInfo
        {
            FileName = executable,
            WorkingDirectory = root,
            UseShellExecute = false,
            CreateNoWindow = true,
            RedirectStandardOutput = true,
            RedirectStandardError = true
        };
        Add(startInfo, "--model", model);
        Add(startInfo, "--mmproj", projector);
        Add(startInfo, "-c", "2048");
        Add(startInfo, "-np", "1");
        Add(startInfo, "--host", "127.0.0.1");
        Add(startInfo, "--port", Port.ToString());

        if (actualMode == AcceleratorMode.Cpu)
        {
            Add(startInfo, "-ngl", "0");
        }
        else
        {
            if (device != null)
            {
                Add(startInfo, "--device", device);
            }
            Add(startInfo, "-ngl", "99");
        }

        _process = new Process
        {
            StartInfo = startInfo,
            EnableRaisingEvents = true
        };
        _process.OutputDataReceived += (_, e) => ForwardLog(e.Data);
        _process.ErrorDataReceived += (_, e) => ForwardLog(e.Data);
        _process.Exited += (_, _) => StatusChanged?.Invoke("SmolVLM server stopped.");

        StatusChanged?.Invoke($"Starting SmolVLM ({actualMode})...");
        if (!_process.Start())
        {
            throw new InvalidOperationException("Could not start llama-server.exe.");
        }

        _process.BeginOutputReadLine();
        _process.BeginErrorReadLine();

        DateTime deadline = DateTime.UtcNow.AddSeconds(90.0);
        while (DateTime.UtcNow < deadline)
        {
            cancellationToken.ThrowIfCancellationRequested();
            if (_process.HasExited)
            {
                throw new InvalidOperationException("SmolVLM stopped during startup. Check Runtime\\server.log.");
            }

            try
            {
                using HttpResponseMessage response = await _healthClient.GetAsync(ApiBaseUrl + "health", cancellationToken);
                if (response.IsSuccessStatusCode)
                {
                    string actualDevice = device ?? (actualMode == AcceleratorMode.Cpu ? "CPU" : "Automatic Vulkan device");
                    StatusChanged?.Invoke("SmolVLM ready on " + actualDevice + ".");
                    _currentStartup = new ServerStartupResult(actualMode.ToString(), actualDevice, modelLabel);
                    return _currentStartup;
                }
            }
            catch (HttpRequestException)
            {
            }
            catch (TaskCanceledException) when (!cancellationToken.IsCancellationRequested)
            {
            }

            await Task.Delay(500, cancellationToken);
        }

        Stop();
        throw new TimeoutException("SmolVLM did not become ready within 90 seconds.");
    }

    private static void Add(ProcessStartInfo info, string name, string value)
    {
        info.ArgumentList.Add(name);
        info.ArgumentList.Add(value);
    }

    private static string? FindVulkanDevice(string executable, string namePart)
    {
        var startInfo = new ProcessStartInfo
        {
            FileName = executable,
            Arguments = "--list-devices",
            UseShellExecute = false,
            CreateNoWindow = true,
            RedirectStandardOutput = true,
            RedirectStandardError = true
        };
        using Process? process = Process.Start(startInfo);
        if (process == null)
        {
            return null;
        }

        string text = process.StandardOutput.ReadToEnd() + Environment.NewLine + process.StandardError.ReadToEnd();
        process.WaitForExit(15000);
        foreach (string line in text.Split('\n'))
        {
            if (!line.Contains(namePart, StringComparison.OrdinalIgnoreCase))
            {
                continue;
            }
            int colon = line.IndexOf(':');
            if (colon > 0)
            {
                string candidate = line[..colon].Trim();
                if (candidate.StartsWith("Vulkan", StringComparison.OrdinalIgnoreCase))
                {
                    return candidate;
                }
            }
        }
        return null;
    }

    private static void RequireFile(string path, string description)
    {
        if (!File.Exists(path))
        {
            throw new FileNotFoundException("Portable " + description + " is missing.", path);
        }
    }

    private void ForwardLog(string? line)
    {
        if (string.IsNullOrWhiteSpace(line))
        {
            return;
        }
        try
        {
            string path = Path.Combine(AppContext.BaseDirectory, "Runtime", "server.log");
            File.AppendAllText(path, $"{DateTime.Now:O} {line}{Environment.NewLine}");
        }
        catch
        {
        }
        if (line.Contains("error", StringComparison.OrdinalIgnoreCase) ||
            line.Contains("listening", StringComparison.OrdinalIgnoreCase))
        {
            StatusChanged?.Invoke(line.Trim());
        }
    }

    public void Stop()
    {
        if (_process == null)
        {
            return;
        }
        try
        {
            if (!_process.HasExited)
            {
                _process.Kill(entireProcessTree: true);
            }
            _process.WaitForExit(5000);
        }
        catch
        {
        }
        _process.Dispose();
        _process = null;
        _currentStartup = null;
    }

    public void Dispose()
    {
        Stop();
        _healthClient.Dispose();
    }
}
