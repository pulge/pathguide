using System;
using System.Net.Http;
using System.Net.Http.Json;
using System.Text.Json;
using System.Threading;
using System.Threading.Tasks;

namespace BADGEv3;

internal sealed class SmolVlmClient : IDisposable
{
    private readonly HttpClient _httpClient;

    public SmolVlmClient(string apiBaseUrl)
    {
        _httpClient = new HttpClient
        {
            BaseAddress = new Uri(apiBaseUrl),
            Timeout = TimeSpan.FromSeconds(90.0)
        };
    }

    public async Task<string> AnalyzeJpegAsync(byte[] jpegData, string instruction, CancellationToken cancellationToken)
    {
        string imageUrl = "data:image/jpeg;base64," + Convert.ToBase64String(jpegData);
        using HttpResponseMessage response = await _httpClient.PostAsJsonAsync(
            "v1/chat/completions",
            new
            {
                max_tokens = 40,
                temperature = 0.0,
                messages = new[]
                {
                    new
                    {
                        role = "user",
                        content = new object[]
                        {
                            new
                            {
                                type = "text",
                                text = instruction
                            },
                            new
                            {
                                type = "image_url",
                                image_url = new
                                {
                                    url = imageUrl
                                }
                            }
                        }
                    }
                }
            },
            cancellationToken);

        string json = await response.Content.ReadAsStringAsync(cancellationToken);
        if (!response.IsSuccessStatusCode)
        {
            throw new InvalidOperationException($"SmolVLM server returned {(int)response.StatusCode}: {json}");
        }

        using JsonDocument document = JsonDocument.Parse(json);
        return document.RootElement
            .GetProperty("choices")[0]
            .GetProperty("message")
            .GetProperty("content")
            .GetString()?.Trim() ?? string.Empty;
    }

    public void Dispose()
    {
        _httpClient.Dispose();
    }
}
