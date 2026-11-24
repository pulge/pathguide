---
title: "Vision model"
type: design
tags: [pathguide, ai, server]
created: 2026-11-23
updated: 2026-11-24
related:
  - "[[ARCHITECTURE]]"
  - "[[SPEC]]"
  - "[[TESTING]]"
  - "[[REFACTOR]]"
---

# Vision model

How PathGuide uses a vision-language model, and how to **swap models without rewriting the server**.

## Current (research plan and desktop source)

| Item | Value |
|---|---|
| Model | SmolVLM (Hugging Face), pre-trained, no fine-tuning, no dataset |
| Variant | The desktop UI defaults to SmolVLM2 500M and offers SmolVLM 500M (legacy). Weights seen in the client's compiled build (2026-11-24): `SmolVLM2-500M-Video-Instruct-Q8_0.gguf` and `SmolVLM-500M-Instruct-Q8_0.gguf`, each with an `mmproj` file, run by a llama.cpp Vulkan `llama-server.exe`. |
| Runtime | The UI starts a local service through `SmolVlmServer` and connects to its API base URL. It offers Intel GPU, automatic Vulkan and CPU. Runtime implementation and tested backend pending. The band bridge's optional `--ai` (alerts/band_vision.py) talks to the same kind of server on `http://127.0.0.1:8085` (the port the client's app log shows) with the OpenAI-style chat call above, asking for vehicle, stairs or crowd; not validated on real pictures. |
| Hardware | Windows PC; GPU **UNKNOWN** |
| Input | camera JPEG + a fixed text prompt |
| Output | The desktop window normalizes the response text and requests a spoken summary from `NavigationGuardrails`. Its implementation is missing. |
| Retry | On an unreliable response, the window retries the same JPEG with a concise instruction. |

Record actual weights, runtime build and hardware after receiving the remaining files and running inference.

## Design goal: the model is a plug-in

The server talks to the model through one interface, so the variant, the runtime, or even the vendor can change
by editing config instead of code:

```csharp
public interface IVisionModel
{
    string Name { get; }                                  // e.g. "smolvlm-500m@llamacpp"
    Task<VisionResult> AnalyzeAsync(byte[] jpeg, CancellationToken ct);
}

public sealed record VisionResult(
    IReadOnlyList<Hazard> Hazards,   // most urgent first
    bool Crowded,
    TrafficLight TrafficLight,       // None, Red, Yellow, Green
    Lighting Lighting,               // Normal, Dim, Dark
    double LatencyMs,
    string RawText);                 // keep the raw answer for debugging and the paper

public sealed record Hazard(string Label, Position Position, Urgency Urgency);  // Left/Center/Right; High/Medium/Low
```

Implementations (pick one in config):

| Backend | When to use | Notes |
|---|---|---|
| `LlamaCppVisionModel` | default candidate | calls a local llama.cpp server (OpenAI-compatible `/v1/chat/completions` with an image). Fast on CPU or GPU; GGUF models. Check that it supports the chosen SmolVLM variant. |
| `OllamaVisionModel` | if they already use Ollama | the same idea over Ollama's HTTP API |
| `PythonVisionModel` | if the current server calls Python transformers | keep it as the baseline for comparison |
| `MockVisionModel` | tests and the simulator | returns scripted results instantly |
| Cloud model (e.g. Gemini, Claude) | **not for the wearer's safety path** | adds internet delay and sends images off the PC. Only for experiments, and only with consent. |

```jsonc
// server config (sketch)
"Vision": {
  "Backend": "LlamaCpp",
  "Endpoint": "http://127.0.0.1:8080",
  "Model": "SmolVLM-500M-Instruct",
  "MaxImageSide": 512,
  "TimeoutMs": 1500
}
```

## Prompt contract

The prompt asks for **JSON only**, so parsing is cheap and the alert wording is decided by the server, not the model:

```
You are the eyes of a blind pedestrian. Look at the image and answer ONLY with JSON:
{"hazards":[{"label":"person|car|motorcycle|bicycle|pole|stairs|hole|wet floor|other",
"position":"left|center|right","urgency":"high|medium|low"}],
"crowded":true|false,"traffic_light":"none|red|yellow|green","lighting":"normal|dim|dark"}
List at most 3 hazards, the most dangerous first. No other text.
```

Rules:
- The server turns `VisionResult` into words (FR-3). **The model never writes the spoken sentence.** This keeps the wording short, consistent, and translatable.
- If the JSON doesn't parse, try one lenient fix (strip code fences, find the first `{...}`). If that fails, count it as "no result" and log the raw text.
- Small models make mistakes. The LiDAR distance always wins over the model on "how close".
- Version the prompts (`prompts/v1.txt`, `v2.txt`...) and record which version produced which test results.

## Choosing a model

Benchmark each candidate on the same fixed set of test images (about 50 frames from the real camera:
people, cars, poles, stairs, traffic lights, dark scenes) and record the results:

| Model | Runtime | Image side | Median latency (ms) | p95 latency (ms) | Valid JSON % | Hazard correct % | Notes |
|---|---|---|---|---|---|---|---|
| (baseline) | | 1280×720 | | | | | |
| | | 512 | | | | | |

Pick the smallest model whose accuracy is acceptable. Response time is the team's main goal, and for
"is something in front of me" the speed difference usually matters more than a few accuracy points.

## Frame size

SmolVLM splits large images into more tiles, which means more tokens and slower answers. The baseline firmware sent 1280×720 frames; it now sends
640×480 (`FRAMESIZE_VGA`, R-01). Going closer to the model's working size (about 384–512 px on the long side,
e.g. `FRAMESIZE_QVGA`) may save more Wi-Fi time and inference time. Measure both.
