// Exercises BotNotifier against a real alert bot. Run by tools/e2e/notifier_check.py, which then checks what the bot received.
//   dotnet run --project tools/e2e/bot_notifier_check -- <bot address> <device key>
using System.Diagnostics;
using Pathguide;

string url = args[0], key = args[1];
int failures = 0;
void Check(string name, bool ok, string detail = "")
{
    Console.WriteLine($"{(ok ? "PASS" : "FAIL")} {name}{(detail == "" ? "" : $"  [{detail}]")}");
    if (!ok) failures++;
}
void WaitIdle(BotNotifier n)
{
    var t = Stopwatch.StartNew();
    while (n.Pending > 0 && t.ElapsedMilliseconds < 5000) Thread.Sleep(10);
}

// 1. real events reach the bot
var logs = new List<string>();
using (var good = new BotNotifier(url, key, logs.Add))
{
    var sw = Stopwatch.StartNew();
    good.Heartbeat(14.597814, 121.033723, 80);
    good.Heartbeat(1, 1, 1);   // inside 5 s of the first: must be skipped, so these coordinates never arrive
    good.Hazard("obstacle_close", 90, 14.597814, 121.033723, 80);
    good.Sos(14.597814, 121.033723, 80);
    Check("posting returns immediately and never waits for the bot", sw.ElapsedMilliseconds < 100, $"{sw.ElapsedMilliseconds} ms");
    WaitIdle(good);
    Check("nothing was reported as a problem", logs.Count == 0, string.Join(" | ", logs));
}

// 2. a wrong device key: one explained message a minute, not one per event
var wrongLogs = new List<string>();
using (var wrong = new BotNotifier(url, "not-the-key", wrongLogs.Add))
{
    wrong.Hazard("obstacle_close", 50);
    WaitIdle(wrong);
    wrong.Hazard("obstacle_close", 40);
    wrong.Sos();
    WaitIdle(wrong);
    Check("a wrong key is reported once", wrongLogs.Count == 1 && wrongLogs[0].Contains("401"), string.Join(" | ", wrongLogs));
    Check("the message says the wearer is not affected and where to read", wrongLogs.Count == 1 && wrongLogs[0].Contains("not affected") && wrongLogs[0].Contains("INTEGRATION.md"));
    Check("the device key is never written to the log", wrongLogs.All(l => !l.Contains("not-the-key")));
}

// 3. the bot is not there at all: the caller still returns at once
var downLogs = new List<string>();
using (var down = new BotNotifier("http://127.0.0.1:9", key, downLogs.Add))
{
    var sw = Stopwatch.StartNew();
    for (int i = 0; i < 50; i++) down.Hazard("obstacle_close", 30);
    long ms = sw.ElapsedMilliseconds;
    Check("50 events to a dead bot return immediately", ms < 200, $"{ms} ms");
    WaitIdle(down);
    Check("a dead bot is reported once", downLogs.Count == 1 && downLogs[0].Contains("not reachable"), string.Join(" | ", downLogs));
    Check("no posts are left hanging", down.Pending == 0);
}

// 4. configuration: off unless a key is set. A real alert-bot.json on this PC must not change the result, so point at one that does not exist.
Environment.SetEnvironmentVariable("PATHGUIDE_ALERT_BOT_FILE", Path.Combine(Path.GetTempPath(), "pathguide-no-such-alert-bot.json"));
Environment.SetEnvironmentVariable("PATHGUIDE_BOT_URL", null);
Environment.SetEnvironmentVariable("PATHGUIDE_DEVICE_KEY", null);
Check("without a device key the notifier is off", BotNotifier.FromConfig() is null);
Environment.SetEnvironmentVariable("PATHGUIDE_BOT_URL", url);
Environment.SetEnvironmentVariable("PATHGUIDE_DEVICE_KEY", key);
using (var fromEnv = BotNotifier.FromConfig())
    Check("with the environment variables set it is on", fromEnv is not null);
Check("a bad address is refused with a clear message", Throws(() => new BotNotifier("not a url", key)));
Check("an empty key is refused", Throws(() => new BotNotifier(url, "  ")));

bool Throws(Action a) { try { a(); return false; } catch (ArgumentException) { return true; } }

Console.WriteLine(failures == 0 ? "DONE ok" : $"DONE {failures} failed");
return failures == 0 ? 0 : 1;
