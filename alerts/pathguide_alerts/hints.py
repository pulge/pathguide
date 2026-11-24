"""Pointers from a log message to the troubleshooting list in docs/RUN-AND-TEST.md.

The ids (T1 to T11) are stable. Line numbers in a document drift, ids do not.
"""

DOC = "docs/RUN-AND-TEST.md"

TOPICS = {
    "T1": "Cannot reach Telegram",
    "T2": "The bot token is missing or Telegram rejected it",
    "T3": "Another program is using the same bot token",
    "T4": "The port is already in use, or an old bot is running",
    "T5": "A config or data file problem",
    "T6": "Nobody receives alerts",
    "T7": "The app page is missing, or says it cannot reach the server",
    "T8": "The sign-in code does not work",
    "T9": "The phone link (tunnel) has problems",
    "T10": "Asked to sign in when it should not, or not asked when it should",
    "T11": "Telegram says Too Many Requests",
}


def see(topic):
    return f"See {DOC}, Troubleshooting {topic} ({TOPICS[topic]})."


def telegram_topic(err):
    """Which troubleshooting topic fits an error from Telegram or from reaching it."""
    low = str(err).lower()
    if "conflict" in low or "terminated by other getupdates" in low:
        return "T3"
    if "too many requests" in low or "retry after" in low:
        return "T11"
    if "unauthorized" in low or low.strip() == "not found":
        return "T2"
    if "chat not found" in low or "blocked by the user" in low or "forbidden" in low or "deactivated" in low:
        return "T6"
    return "T1"  # no connection, a timeout, DNS, or a captive-portal page instead of Telegram


def explain(err):
    """One sentence for a log line: what it probably means, and where to read more."""
    topic = telegram_topic(err)
    meaning = {
        "T1": "The bot cannot talk to Telegram (internet, DNS, or a Wi-Fi sign-in page).",
        "T2": "Telegram rejected the bot token. Copy it again from @BotFather into PATHGUIDE_BOT_TOKEN in .env.",
        "T3": "Another program is polling Telegram with this same bot token. Stop the other one.",
        "T11": "Telegram is asking this bot token to slow down. The bot now waits as long as Telegram says. Stop every other copy using this token (another PC, the hosted copy, a container), wait a minute, then start one.",
        "T6": "Telegram would not deliver to that chat. The person may need to send /start to the bot again.",
    }[topic]
    return f"{meaning} {see(topic)}"
