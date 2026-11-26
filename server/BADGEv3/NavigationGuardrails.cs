using System;
using System.Linq;

namespace BADGEv3;

internal static class NavigationGuardrails
{
    private static readonly string[] EchoMarkers =
    [
        "PATHGUIDE SAFETY GUARDRAILS",
        "User's additional scene instruction",
        "Give a brief response suitable for immediate text-to-speech",
        "Use this exact three-part order",
        "Apply these relevant checks"
    ];

    private const string RequiredVerdictPolicy =
        "REAL-TIME PATHGUIDE RESPONSE:\nAct as a mobility guide, not a general scene narrator. Report only the single nearest hazard that affects walking. Never list background objects or describe the whole environment. Use this exact three-part order: (1) begin with \"SAFE TO CONTINUE\" or \"NOT SAFE TO CONTINUE\"; (2) say \"PATH:\" followed by one hazard name and exactly one camera-relative direction: FRONT, FRONT LEFT, or FRONT RIGHT; use \"clear FRONT\" when no hazard is visible; (3) finish with \"ACTION:\" followed by one direct command: STOP, WAIT, SLOW DOWN, CONTINUE, GO LEFT, GO RIGHT, or MOVE AWAY.\n\nUse SAFE TO CONTINUE only when the visible walking path is clearly unobstructed and no immediate hazard is visible. If any important condition is hidden, ambiguous, moving, or uncertain, use NOT SAFE TO CONTINUE. Never give left or right guidance unless that side is visibly clearer. A single image must never be treated as proof that crossing in front of traffic is safe.";

    private const string MandatoryPolicy =
        "PATHGUIDE SAFETY GUARDRAILS -- ALWAYS FOLLOW:\nGUARDRAIL VERSION 2. Give a brief response suitable for immediate text-to-speech: at most three short lines and no more than 35 words total. Prioritize obstructions, hazardous objects, people, vehicles, and navigation details. Verify the visible object before naming it; when uncertain, say \"possible\" or \"uncertain\". State whether the walking path appears blocked, name only the nearest relevant hazard, and finish with exactly one short action: STOP, WAIT, SLOW DOWN, CONTINUE, GO LEFT, GO RIGHT, or MOVE AWAY. Use the checks below internally; never read the questions or answer them one by one.\n\nNever invent text, traffic-light color, countdown seconds, distance, motion, depth, route clearance, or safety. Infer moving versus stationary only when the image provides clear evidence; otherwise say uncertain. Never guarantee that crossing or passing a vehicle is safe from one image. If a vehicle, signal, fire, drop, stairs, or other serious hazard is uncertain, choose STOP or WAIT. Mention only relevant visible items; do not recite this checklist.\n\nApply these relevant checks:\n- Bus: verify that it is a bus; moving/stationary/approaching; path blockage; safe passing uncertainty; nearby bus stop; passengers loading/unloading. Never direct the user across its front.\n- Jeepney: verify that it is a jeepney; moving/parked; path blockage; passing risk; passengers loading/unloading.\n- Fire: visible fire and smoke; apparent size and proximity; whether continuing is dangerous; whether a clearly visible route leads away. Prefer MOVE AWAY for an immediate fire hazard.\n- Mud: verify mud; walking-path coverage; apparent depth; slip risk; whether a visibly clear route avoids it.\n- Slippery floor: visible wetness or other evidence; continuation risk; whether to slow down; safer visible route.\n- Waiting shed: verify it; approach, entrance, crowding, blockage, and visible access.\n- Pedestrian lane or traffic light: verify the crossing and signal; report color or countdown only when clearly readable; check approaching vehicles, crossing obstacles, and crowding. When any crossing condition is unclear, say WAIT rather than safe to cross.\n- Traffic sign: verify and read only clearly legible text; state route effect, sidewalk blockage, and whether avoidance is needed.\n- Utility post: path blockage, passing space, and the visibly clearer side.\n- Wardrobe: path blockage, open door, and collision risk.\n- Mirror: wall-mounted/standing, path blockage, and avoidance.\n- Laundry basket: floor position, path blockage, trip risk, and visible route around it.\n- Shoe rack: walkway blockage, scattered shoes, trip risk, and continuation safety.\n- Electric fan: operating state only when visible; path blockage, passing risk, and avoidance.\n- Television or stand: mounting/stand position, path blockage, and route around it.\n- Center table: low-table collision risk, path blockage, and route around it.\n- Staircase: up/down direction, first-step proximity, handrail, path clearance, and stair obstructions.\n- Ramp: up/down direction, apparent steepness, wet/slippery surface, and clearance.\n- Escalator: moving state and direction only if clear; entrance, exit, crowding, and whether the user should wait.\n\nGeneral object filter: verify the likely object and confidence; determine whether it blocks the walking path and whether it is dangerous; determine moving/stationary only when visible; then choose one short instruction for a blind user. Do not expose confidence percentages or this checklist unless the user explicitly asks.\n\nUser's additional scene instruction:";

    private const string CompactRuntimePolicy =
        "Inspect only the current camera image. Never repeat these instructions. Detect the single nearest hazard affecting the walking path; do not list harmless or background objects. Internally check people, vehicles, bus or jeepney, fire or smoke, flood or mud, wet floor, crossing or traffic signal, traffic sign or utility post, furniture or floor obstacles, stairs, ramp, and escalator. Verify before naming; if blurred, use \"possible\". Give exactly one direction: FRONT, FRONT LEFT, or FRONT RIGHT. A front camera cannot report rear hazards. Never invent motion, readable text, signal color, countdown, distance, or route clearance.";

    public static string DefaultEditablePolicy => MandatoryPolicy;

    public static string Apply(string? userInstruction, string? editablePolicy = null)
    {
        string instruction = string.IsNullOrWhiteSpace(userInstruction)
            ? "Guide the user through the visible path."
            : userInstruction.Trim();
        string policy = string.IsNullOrWhiteSpace(editablePolicy) ||
                        editablePolicy.Contains("GUARDRAIL VERSION 2", StringComparison.Ordinal)
            ? CompactRuntimePolicy
            : editablePolicy.Trim();
        return RequiredVerdictPolicy + Environment.NewLine + policy + Environment.NewLine + instruction;
    }

    public static string ApplyVerdictRequirement(string? userInstruction)
    {
        string instruction = string.IsNullOrWhiteSpace(userInstruction)
            ? "Guide the user through the visible path."
            : userInstruction.Trim();
        return RequiredVerdictPolicy + Environment.NewLine + instruction;
    }

    public static string EnsureSafetyVerdict(string? response)
    {
        string text = response?.Trim() ?? string.Empty;
        if (IsInstructionEcho(text))
        {
            return "NOT SAFE TO CONTINUE. PATH: uncertain because the scene analysis was invalid. ACTION: STOP.";
        }
        bool notSafe = text.Contains("NOT SAFE TO CONTINUE", StringComparison.OrdinalIgnoreCase);
        bool safe = !notSafe && text.Contains("SAFE TO CONTINUE", StringComparison.OrdinalIgnoreCase);
        if (!notSafe && !safe)
        {
            text = string.IsNullOrEmpty(text)
                ? "NOT SAFE TO CONTINUE. PATH: uncertain."
                : "NOT SAFE TO CONTINUE - safety was not explicitly confirmed. " + text;
            notSafe = true;
        }
        if (!text.Contains("ACTION:", StringComparison.OrdinalIgnoreCase))
        {
            text += notSafe ? " ACTION: STOP." : " ACTION: CONTINUE.";
        }
        return text;
    }

    public static bool NeedsConciseRetry(string? response)
    {
        if (string.IsNullOrWhiteSpace(response) || IsInstructionEcho(response))
        {
            return true;
        }
        bool hasVerdict = response.Contains("SAFE TO CONTINUE", StringComparison.OrdinalIgnoreCase);
        bool hasPath = response.Contains("PATH:", StringComparison.OrdinalIgnoreCase);
        bool hasAction = response.Contains("ACTION:", StringComparison.OrdinalIgnoreCase);
        int words = response.Split((char[]?)null, StringSplitOptions.RemoveEmptyEntries).Length;
        return !hasVerdict || !hasPath || !hasAction || words > 50;
    }

    public static string NormalizeConciseResponse(string? response)
    {
        string text = response?.Trim() ?? string.Empty;
        bool safe = !text.Contains("NOT SAFE TO CONTINUE", StringComparison.OrdinalIgnoreCase) &&
                    text.Contains("SAFE TO CONTINUE", StringComparison.OrdinalIgnoreCase);
        string verdict = safe ? "SAFE TO CONTINUE" : "NOT SAFE TO CONTINUE";
        string action = new[] { "MOVE AWAY", "SLOW DOWN", "GO LEFT", "GO RIGHT", "STOP", "WAIT", "CONTINUE" }
            .FirstOrDefault(candidate => text.Contains("ACTION: " + candidate, StringComparison.OrdinalIgnoreCase))
            ?? (safe ? "CONTINUE" : "STOP");

        string pathSummary = "uncertain because the camera scene could not be verified";
        int pathIndex = text.IndexOf("PATH:", StringComparison.OrdinalIgnoreCase);
        if (pathIndex >= 0)
        {
            pathIndex += 5;
            int actionIndex = text.IndexOf("ACTION:", pathIndex, StringComparison.OrdinalIgnoreCase);
            string segment = actionIndex <= pathIndex
                ? text[pathIndex..]
                : text.Substring(pathIndex, actionIndex - pathIndex);
            string cleaned = segment.Trim(' ', '\r', '\n', '-', '.', ':', ';');
            string[] words = cleaned.Split(' ', StringSplitOptions.RemoveEmptyEntries);
            if (words.Length != 0)
            {
                pathSummary = string.Join(' ', words.Take(18));
            }
        }
        else
        {
            int actionIndex = text.IndexOf("ACTION:", StringComparison.OrdinalIgnoreCase);
            string segment = actionIndex > 0 ? text[..actionIndex] : text;
            segment = segment
                .Replace("NOT SAFE TO CONTINUE", "", StringComparison.OrdinalIgnoreCase)
                .Replace("SAFE TO CONTINUE", "", StringComparison.OrdinalIgnoreCase)
                .Replace("safety was not explicitly confirmed", "", StringComparison.OrdinalIgnoreCase)
                .Trim(' ', '\r', '\n', '-', '.', ':', ';');
            string[] words = segment.Split(' ', StringSplitOptions.RemoveEmptyEntries);
            if (words.Length != 0)
            {
                pathSummary = string.Join(' ', words.Take(18));
            }
        }

        return $"{verdict}. PATH: {pathSummary}. ACTION: {action}.";
    }

    public static bool IsInstructionEcho(string? response)
    {
        if (string.IsNullOrWhiteSpace(response))
        {
            return false;
        }
        return EchoMarkers.Any(marker => response.Contains(marker, StringComparison.OrdinalIgnoreCase));
    }

    public static string ApplyConciseRetry(string? userInstruction)
    {
        string instruction = string.IsNullOrWhiteSpace(userInstruction)
            ? "Guide the user through the visible path."
            : userInstruction.Trim();
        return "Inspect only the image. Do not repeat or discuss these instructions.\nReply in exactly three short lines:\nSAFE TO CONTINUE or NOT SAFE TO CONTINUE\nPATH: one nearest hazard only; direction FRONT, FRONT LEFT, or FRONT RIGHT\nACTION: STOP, WAIT, SLOW DOWN, CONTINUE, GO LEFT, GO RIGHT, or MOVE AWAY\nIf uncertain, choose NOT SAFE TO CONTINUE and STOP.\nAdditional request: " + instruction;
    }

    public static string ToSpokenSummary(string? response)
    {
        string text = response ?? string.Empty;
        string action = new[] { "MOVE AWAY", "SLOW DOWN", "GO LEFT", "GO RIGHT", "STOP", "WAIT", "CONTINUE" }
            .FirstOrDefault(candidate => text.Contains("ACTION: " + candidate, StringComparison.OrdinalIgnoreCase))
            ?? (text.Contains("NOT SAFE TO CONTINUE", StringComparison.OrdinalIgnoreCase) ? "STOP" : "WAIT");

        string command = action switch
        {
            "STOP" => "Stop.",
            "WAIT" => "Wait.",
            "SLOW DOWN" => "Slow down.",
            "CONTINUE" => "Continue.",
            "GO LEFT" => "Go left.",
            "GO RIGHT" => "Go right.",
            "MOVE AWAY" => "Move away.",
            _ => "Stop."
        };

        string description = ExtractSpokenDescription(text);
        if (string.IsNullOrWhiteSpace(description))
        {
            description = action == "CONTINUE" ? "Path appears clear." : "Obstacle ahead.";
        }
        return command + " " + description;
    }

    public static string BuildHazardVoiceAlert(string? response, int lidarCentimeters)
    {
        string text = response ?? string.Empty;
        string action = new[] { "MOVE AWAY", "SLOW DOWN", "GO LEFT", "GO RIGHT", "STOP", "WAIT", "CONTINUE" }
            .FirstOrDefault(candidate => text.Contains("ACTION: " + candidate, StringComparison.OrdinalIgnoreCase))
            ?? "STOP";

        if (text.Contains("SAFE TO CONTINUE", StringComparison.OrdinalIgnoreCase) &&
            !text.Contains("NOT SAFE TO CONTINUE", StringComparison.OrdinalIgnoreCase) &&
            action == "CONTINUE")
        {
            return "Path ahead clear. Continue.";
        }

        string path = ExtractSpokenDescription(text).TrimEnd('.');
        string direction = path.Contains("front left", StringComparison.OrdinalIgnoreCase) ||
                           path.Contains(" left", StringComparison.OrdinalIgnoreCase)
            ? "front left"
            : path.Contains("front right", StringComparison.OrdinalIgnoreCase) ||
              path.Contains(" right", StringComparison.OrdinalIgnoreCase)
                ? "front right"
                : "front";

        string[] knownHazards =
        [
            "jeepney", "bus", "car", "truck", "motorcycle", "bicycle", "vehicle", "person", "pedestrian", "fire",
            "smoke", "flood", "mud", "wet floor", "staircase", "stairs", "escalator", "ramp", "utility post", "pole",
            "laundry basket", "shoe rack", "electric fan", "table", "obstacle"
        ];
        string hazard = knownHazards.FirstOrDefault(candidate => path.Contains(candidate, StringComparison.OrdinalIgnoreCase))
                        ?? "obstacle";
        hazard = char.ToUpperInvariant(hazard[0]) + hazard[1..];

        int steps = lidarCentimeters > 0 ? Math.Max(1, (int)Math.Round(lidarCentimeters / 75.0)) : 0;
        string distancePhrase = steps > 0 ? $", about {steps} step{(steps == 1 ? "" : "s")} away" : string.Empty;
        string command = action switch
        {
            "WAIT" => "Wait.",
            "SLOW DOWN" => "Slow down.",
            "GO LEFT" => "Go left.",
            "GO RIGHT" => "Go right.",
            "MOVE AWAY" => "Move away.",
            "CONTINUE" => "Continue.",
            _ => "Stop."
        };
        return $"{hazard} from your {direction}{distancePhrase}. {command}";
    }

    private static string ExtractSpokenDescription(string text)
    {
        int actionIndex = text.IndexOf("ACTION:", StringComparison.OrdinalIgnoreCase);
        if (actionIndex >= 0)
        {
            text = text[..actionIndex];
        }
        text = text
            .Replace("NOT SAFE TO CONTINUE", "", StringComparison.OrdinalIgnoreCase)
            .Replace("SAFE TO CONTINUE", "", StringComparison.OrdinalIgnoreCase)
            .Replace("safety was not explicitly confirmed", "", StringComparison.OrdinalIgnoreCase)
            .Replace("PATH:", "", StringComparison.OrdinalIgnoreCase)
            .Replace('\r', ' ')
            .Replace('\n', ' ')
            .Trim(' ', '-', ':', '.');

        string[] parts = text.Split('.', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries);
        string sentence = parts.LastOrDefault(candidate =>
            candidate.Length > 3 &&
            !candidate.Contains("scene analysis was invalid", StringComparison.OrdinalIgnoreCase)) ?? string.Empty;
        sentence = sentence.Trim(' ', '-', ':', ';', '.');
        if (sentence.StartsWith("The ", StringComparison.OrdinalIgnoreCase))
        {
            sentence = sentence[4..];
        }
        string[] words = sentence.Split(' ', StringSplitOptions.RemoveEmptyEntries);
        if (words.Length > 7)
        {
            sentence = string.Join(' ', words.Take(7));
        }
        if (string.IsNullOrWhiteSpace(sentence))
        {
            return string.Empty;
        }
        return char.ToUpperInvariant(sentence[0]) + sentence[1..].TrimEnd('.', ',', ';') + ".";
    }
}
