// The admin dialog: setup checklist, phones, caregivers, test data switch, offline timeout, pair code (owner), and a Telegram test message.
// The server decides who is an admin; this file only draws what the server returns.
import { hintFor } from "./hints.ts";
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
  wearer?: { paired: boolean; name: string | null; sharing: boolean; last_location_ago: number | null };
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
  const wearerBox = $("admin-wearer");
  const wearerState = $("admin-wearer-state");
  const wearerNew = $<HTMLButtonElement>("admin-wearer-new");
  const wearerCodeEl = $("admin-wearer-code");
  const wearerRemove = $<HTMLButtonElement>("admin-wearer-remove");
  const contentEl = $("admin-content");
  const tabs = Array.from(dialog.querySelectorAll<HTMLButtonElement>('[role="tab"]'));
  let timer = 0;
  let accepting = true;

  function selectTab(tab: HTMLButtonElement): void {
    for (const item of tabs) {
      const selected = item === tab;
      item.setAttribute("aria-selected", String(selected));
      item.tabIndex = selected ? 0 : -1;
      $(item.getAttribute("aria-controls")!).hidden = !selected;
    }
    contentEl.scrollTop = 0;
  }

  for (const [index, tab] of tabs.entries()) {
    tab.addEventListener("click", () => selectTab(tab));
    tab.addEventListener("keydown", (event) => {
      let next: number;
      if (event.key === "ArrowRight") next = (index + 1) % tabs.length;
      else if (event.key === "ArrowLeft") next = (index + tabs.length - 1) % tabs.length;
      else if (event.key === "Home") next = 0;
      else if (event.key === "End") next = tabs.length - 1;
      else return;
      event.preventDefault();
      selectTab(tabs[next]);
      tabs[next].focus();
    });
  }

  // A short message, and when something went wrong the possible reasons: a tooltip, and a "Why?" button that works on a phone.
  const say = (text: string, hint = ""): void => {
    resultEl.replaceChildren();
    resultEl.title = hint;
    if (!text) return;
    resultEl.append(text);
    if (!hint) return;
    const why = el("button", "why", "Why?");
    why.type = "button";
    why.title = hint;
    why.setAttribute("aria-expanded", "false");
    const detail = el("span", "why-detail", hint);
    detail.hidden = true;
    why.addEventListener("click", () => {
      detail.hidden = !detail.hidden;
      why.setAttribute("aria-expanded", String(!detail.hidden));
    });
    resultEl.append(" ", why, " ", detail);
  };
  const fail = (e: unknown): void => say((e as Error).message, hintFor(e));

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
            fail(e);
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
              fail(e);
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
    wearerBox.hidden = !ov.me.owner;
    const w = ov.wearer;
    wearerState.textContent = !w || !w.paired
      ? "No phone is paired as the wearer's, so there is no wearer location."
      : `${w.name} is the wearer's phone. ` + (w.sharing ? `Sharing live location; last update ${ago(w.last_location_ago)}.` : "Not sharing live location right now.");
    wearerRemove.hidden = !w || !w.paired;

    accepting = ov.settings.accept_mock_events;
    switchEl.setAttribute("aria-checked", String(accepting));
    switchWordEl.textContent = accepting ? "On" : "Off";
  }

  async function refresh(): Promise<void> {
    try {
      render((await http.adminOverview()) as Overview);
    } catch (e) {
      fail(e);
    }
  }

  function close(): void {
    dialog.hidden = true;
    pairCodeEl.hidden = true;
    pairCodeEl.textContent = "";
    wearerCodeEl.hidden = true;
    wearerCodeEl.textContent = "";
    window.clearInterval(timer);
    document.removeEventListener("keydown", onKey);
    $("admin-open").focus({ preventScroll: true });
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
      fail(e);
    }
  });
  msgBtn.addEventListener("click", async () => {
    msgBtn.disabled = true;
    say("Sending...");
    try {
      const r = await http.adminTestMessage();
      say(r.caregivers === 0 ? "Nobody is paired in Telegram yet." : `Sent to ${r.sent} of ${r.caregivers} caregivers. Check Telegram.`);
    } catch (e) {
      fail(e);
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
      fail(e);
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
      fail(e);
    }
    pairBtn.disabled = false;
  });
  wearerNew.addEventListener("click", async () => {
    wearerNew.disabled = true;
    try {
      const r = await http.adminWearerCode();
      wearerCodeEl.textContent = r.code;
      wearerCodeEl.hidden = false;
      say(`On the wearer's phone, open the bot in Telegram and send: /wearer ${r.code}. Type exactly that, with the number. It works once, for ${Math.round(r.expires_in / 60)} minutes.`);
    } catch (e) {
      fail(e);
    }
    wearerNew.disabled = false;
  });
  wearerRemove.addEventListener("click", async () => {
    wearerRemove.disabled = true;
    try {
      await http.adminWearerRevoke();
      say("The wearer's phone was removed and the shown position was cleared.");
      await refresh();
    } catch (e) {
      fail(e);
    }
    wearerRemove.disabled = false;
  });
  closeBtn.addEventListener("click", close);

  return {
    open(): void {
      say("");
      selectTab(tabs[0]);
      dialog.hidden = false;
      document.addEventListener("keydown", onKey);
      void refresh();
      timer = window.setInterval(() => void refresh(), 5000);
      closeBtn.focus({ preventScroll: true });
    },
  };
}
