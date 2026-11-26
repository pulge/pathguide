using System.Text.Json;

namespace Pathguide;

internal sealed record UserPreferences(
    int ModelIndex = 0,
    int BackendIndex = 0,
    int CameraIndex = 0,
    bool WindowsVoiceEnabled = true,
    int AnalysisIntervalSeconds = 3,
    string Esp32Address = "",
    int Esp32Port = 9999,
    string StoplightAddress = "",
    int StoplightPort = 10002,
    bool Esp32AudioEnabled = false,
    int Esp32AudioVolumePercent = 160,
    bool AutoFlashlightEnabled = true,
    bool GuardrailsEnabled = true,
    string ScenePrompt = "Guide the user through the visible path. Prioritize immediate obstructions, hazards, people, and vehicles.",
    int LidarSafeDistanceCm = 120,
    string LidarUnit = "cm",
    string GuardrailsPolicy = "",
    int GuardrailsVersion = 2)
{
    private static readonly string DirectoryPath = Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Pathguide");
    private static readonly string FilePath = Path.Combine(DirectoryPath, "preferences.json");

    public static UserPreferences Load()
    {
        try
        {
            if (!File.Exists(FilePath)) return new UserPreferences();
            return JsonSerializer.Deserialize<UserPreferences>(File.ReadAllText(FilePath))
                   ?? new UserPreferences();
        }
        catch { return new UserPreferences(); }
    }

    public void Save()
    {
        try
        {
            Directory.CreateDirectory(DirectoryPath);
            File.WriteAllText(FilePath, JsonSerializer.Serialize(this,
                new JsonSerializerOptions { WriteIndented = true }));
        }
        catch { }
    }
}
