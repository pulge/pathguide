// What an error means and what to try, shown with the short message (a tooltip, and a "Why?" button for phones).
// T4, T5, T6, T7, T8 and T9 are headings in docs/RUN-AND-TEST.md, section 7.

export const NETWORK_HINT =
  "Possible reasons: the bot is not running, or was just restarted; this device lost its internet or Wi-Fi; " +
  "the phone link (tunnel) was closed or its address changed; or an old copy of the bot is answering on that port. " +
  "Try: python tools/pathguide.py check. See docs/RUN-AND-TEST.md, T4, T7 and T9.";

export const CODE_HINT =
  "A sign-in code lasts 10 minutes, works once, and 5 wrong tries cancel every code. " +
  "Run python tools/pathguide.py code on the PC (or send /appcode in Telegram) for a new one. " +
  "See docs/RUN-AND-TEST.md, T8.";

/** A short message plus the possible reasons, so the screen can say what happened and why it may have. */
export class HintedError extends Error {
  readonly hint: string;
  constructor(message: string, hint: string) {
    super(message);
    this.hint = hint;
  }
}

export function hintFor(e: unknown): string {
  return e instanceof HintedError ? e.hint : "";
}

/** The likely reasons for an answer the bot gave. */
export function statusHint(status: number): string {
  if (status === 400)
    return "The bot refused the value. Check what was typed (the allowed range is shown under the box). If it keeps happening, this page and the bot may be different versions: restart the bot (docs/RUN-AND-TEST.md, T4).";
  if (status === 403)
    return "Only admins can do this, and some actions only the owner. The owner can make you an admin in Admin > Caregivers. If you were an admin a moment ago, the owner may have removed you.";
  if (status === 404 || status === 405)
    return "The bot does not know this action. An older copy of the bot may still be running: stop it and start the bot again (docs/RUN-AND-TEST.md, T4).";
  if (status === 502 || status === 503 || status === 504)
    return "The phone link or the host in front of the bot could not reach it. Is the bot still running, and is the link still open? See docs/RUN-AND-TEST.md, T9.";
  if (status >= 500)
    return "The bot hit an error. Look in the bot's window for the line that explains it, then see docs/RUN-AND-TEST.md, T5 and T6.";
  return "Unexpected answer from the bot. Look in the bot's window for a line that explains it, or run: python tools/pathguide.py check.";
}
