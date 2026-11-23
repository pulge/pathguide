// The admin dialog: setup checklist, phones, caregivers, test data switch, offline timeout, pair code (owner), and a Telegram test message.
// The server decides who is an admin; this file only draws what the server returns.
import type { HttpSource } from "./http-source";

interface Check { id: string; state: "ok" | "warn" | "todo"; label: string; detail: string }
interface Phone { id: string; name: string; admin: boolean; current: boolean; last_seen_ago: number | null }
interface Caregiver { id: string; name: string; role: "owner" | "admin" | "guardian"; via_config: boolean }
interface Overview {
  checks: Check[];
  me: { owner: boolean };
  caregivers: Caregiver[];
  phones: Phone[];
  device: { online: boolean; last_event_ago: number | null; last_real_ago: number | null; last_test_ago: number | null; battery: number | null };
  settings: { accept_mock_events: boolean; offline_after_sec: number };
}

const WORD: Record<Check["state"], string> = { ok: "OK", warn: "Check", todo: "To do" };
const $ = <T extends HTMLElement>(id: string): T => document.getElementById(id) as T;

function ago(sec: number | null, never = "none yet"): string {
  if (sec === null) return never;
  if (sec < 60) return `${sec} s ago`;
  if (sec < 3600) return `${Math.floor(sec / 60)} min ago`;
  return `${Math.floor(sec / 3600)} h ago`;
}

function el<K extends keyof HTMLElementTagNameMap>(tag: K, className = "", text = ""): HTMLElementTagNameMap[K] {
  const e = document.createElement(tag);
  if (className) e.className = className;
  if (text) e.textContent = text;
  return e;
}

export function setupAdmin(http: HttpSource): { open: () => void } {
  const dialog = $("admin");
  const closeBtn = $<HTMLButtonElement>("admin-close");
  const checksEl = $("admin-checks");
  const phonesEl = $("admin-phones");
  const caregiversEl = $("admin-caregivers");
  const deviceEl = $("admin-device");
  const switchEl = $<HTMLButtonElement>("admin-test");
  const switchWordEl = $("admin-test-word");
  const msgBtn = $<HTMLButtonElement>("admin-msg");
  const resultEl = $("admin-result");
  const offlineEl = $<HTMLInputElement>("admin-offline");
  const offlineSave = $<HTMLButtonElement>("admin-offline-save");
  const pairBox = $("admin-pair");
  const pairBtn = $<HTMLButtonElement>("admin-pair-new");
  const pairCodeEl = $("admin-pair-code");
  let timer = 0;
  let accepting = true;

  const say = (text: string): void => {
    resultEl.textContent = text;
  };

  function render(ov: Overview): void {
    checksEl.replaceChildren(
      ...ov.checks.map((c) => {
        const li = el("li");
        li.append(el("span", `pill ${c.state}`, ""));
        (li.firstChild as HTMLElement).append(el("i"), document.createTextNode(WORD[c.state]));
        const text = el("div", "grow");
        text.append(el("strong", "", c.label), el("small", "", c.detail));
        li.append(text);
        return li;
      }),
    );

    phonesEl.replaceChildren(
      ...ov.phones.map((p) => {
        const li = el("li");
        const text = el("div", "grow");
        const tags = [p.admin ? "Admin" : "", p.current ? "This phone" : ""].filter(Boolean).join(" · ");
        text.append(el("strong", "", p.name + (tags ? `  (${tags})` : "")), el("small", "", `Last seen ${ago(p.last_seen_ago, "not since the bot started")}`));
        const out = el("button", "ghost", p.current ? "Sign out this phone" : "Sign out");
        out.type = "button";
        out.addEventListener("click", async () => {
          out.disabled = true;
          try {
            await http.adminRevoke(p.id);
            say(`${p.name}'s phone was signed out.`);
            await refresh();
          } catch (e) {
            say((e as Error).message);
            out.disabled = false;
          }
        });
        li.append(text, out);
        return li;
      }),
    );
    if (ov.phones.length === 0) phonesEl.replaceChildren(el("li", "", "No phones are signed in."));

    caregiversEl.replaceChildren(
      ...ov.caregivers.map((c) => {
        const li = el("li");
        const label = c.role === "owner" ? "Owner" : c.role === "admin" ? "Admin" : "Caregiver";
        const note =
          c.role === "owner"
            ? "Always an admin. Cannot be removed."
            : c.role === "admin"
              ? c.via_config
                ? "Admin set in config.json: change it there."
                : ov.me.owner
                  ? "Can open this Admin page."
                  : "Only the owner can remove an admin."
              : "Sees the wearer and can acknowledge an SOS.";
        const text = el("div", "grow");
        text.append(el("strong", "", `${c.name}  (${label})`), el("small", "", note));
        li.append(text);

        // anyone on this page can add an admin; only the owner can remove one; the owner is fixed
        const grant = c.role === "guardian";
        const revoke = c.role === "admin" && ov.me.owner && !c.via_config;
        if (grant || revoke) {
          const btn = el("button", "ghost", grant ? "Make admin" : "Remove admin");
          btn.type = "button";
          btn.addEventListener("click", async () => {
            btn.disabled = true;
            try {
              await http.adminSetAdmin(c.id, grant);
              say(grant ? `${c.name} is now an admin.` : `${c.name} is no longer an admin.`);
              await refresh();
            } catch (e) {
              say((e as Error).message);
              btn.disabled = false;
            }
          });
          li.append(btn);
        }
        return li;
      }),
    );

    const d = ov.device;
    deviceEl.textContent =
      `Device: ${d.online ? "online" : "offline or not heard yet"}. ` +
      `Last real event: ${ago(d.last_real_ago)}. Last test event: ${ago(d.last_test_ago)}.` +
      (d.battery === null ? "" : ` Battery ${d.battery}%.`);

    // do not overwrite a number the person is typing
    if (document.activeElement !== offlineEl) offlineEl.value = String(ov.settings.offline_after_sec);
    pairBox.hidden = !ov.me.owner;

    accepting = ov.settings.accept_mock_events;
    switchEl.setAttribute("aria-checked", String(accepting));
    switchWordEl.textContent = accepting ? "On" : "Off";
  }

  async function refresh(): Promise<void> {
    try {
      render((await http.adminOverview()) as Overview);
    } catch (e) {
      say((e as Error).message);
    }
  }

  function close(): void {
    dialog.hidden = true;
    pairCodeEl.hidden = true;
    pairCodeEl.textContent = "";
    window.clearInterval(timer);
    document.removeEventListener("keydown", onKey);
  }
  const onKey = (e: KeyboardEvent): void => {
    if (e.key === "Escape") close();
  };

  switchEl.addEventListener("click", async () => {
    try {
      await http.adminSetTestData(!accepting);
      say(accepting ? "Test data is now refused. Only real events are accepted." : "Test data is now accepted.");
      await refresh();
    } catch (e) {
      say((e as Error).message);
    }
  });
  msgBtn.addEventListener("click", async () => {
    msgBtn.disabled = true;
    say("Sending...");
    try {
      const r = await http.adminTestMessage();
      say(r.caregivers === 0 ? "Nobody is paired in Telegram yet." : `Sent to ${r.sent} of ${r.caregivers} caregivers. Check Telegram.`);
    } catch (e) {
      say((e as Error).message);
    }
    msgBtn.disabled = false;
  });
  offlineSave.addEventListener("click", async () => {
    const n = Number(offlineEl.value);
    if (!Number.isInteger(n) || n < 30 || n > 3600) {
      say("Enter a whole number of seconds from 30 to 3600.");
      return;
    }
    offlineSave.disabled = true;
    try {
      await http.adminSetOffline(n);
      say(`Caregivers are told the band is offline after ${n} seconds without a signal.`);
      await refresh();
    } catch (e) {
      say((e as Error).message);
    }
    offlineSave.disabled = false;
  });
  pairBtn.addEventListener("click", async () => {
    pairBtn.disabled = true;
    try {
      const r = await http.adminNewPairCode();
      pairCodeEl.textContent = r.code;
      pairCodeEl.hidden = false;
      say("This is the new pair code. It is shown once; the old one no longer works for new caregivers.");
    } catch (e) {
      say((e as Error).message);
    }
    pairBtn.disabled = false;
  });
  closeBtn.addEventListener("click", close);

  return {
    open(): void {
      say("");
      dialog.hidden = false;
      document.addEventListener("keydown", onKey);
      void refresh();
      timer = window.setInterval(() => void refresh(), 5000);
      closeBtn.focus({ preventScroll: true });
    },
  };
}
