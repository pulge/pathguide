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
  routes?: { enabled: boolean; consent: boolean; consent_by: string | null; recording: boolean; walks: number; needed: number; familiar_cells: number; places: number; has_sample: boolean; settings: { familiar_walks: number; depart_m: number; depart_min: number }; retention_days: number };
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
  const pairLinkEl = $("admin-pair-link");
  const pairAnchor = $<HTMLAnchorElement>("admin-pair-anchor");
  const wearerBox = $("admin-wearer");
  const routesBox = $("admin-routes");
  const routesState = $("admin-routes-state");
  const routesOn = $<HTMLButtonElement>("admin-routes-on");
  const routesWord = $("admin-routes-word");
  const routesWalks = $<HTMLInputElement>("admin-routes-walks");
  const routesM = $<HTMLInputElement>("admin-routes-m");
  const routesMin = $<HTMLInputElement>("admin-routes-min");
  const routesSave = $<HTMLButtonElement>("admin-routes-save");
  const routesSample = $<HTMLButtonElement>("admin-routes-sample");
  const routesDelete = $<HTMLButtonElement>("admin-routes-delete");
  const placesEl = $("admin-places");
  let routesAreOn = false;
  let placesShown = "";
  let deleteArmed = 0;
  const tellMap = (): void => void document.dispatchEvent(new Event("pathguide:routes"));
  const wearerState = $("admin-wearer-state");
  const wearerNew = $<HTMLButtonElement>("admin-wearer-new");
  const wearerCodeEl = $("admin-wearer-code");
  const wearerLinkEl = $("admin-wearer-link");
  const wearerAnchor = $<HTMLAnchorElement>("admin-wearer-anchor");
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
        // only the owner can hand ownership on; it asks for a second click, because only the new owner can undo it
        if (ov.me.owner && c.role !== "owner") {
          const own = el("button", "ghost", "Make owner");
          own.type = "button";
          let armed = 0;
          own.addEventListener("click", async () => {
            if (!armed || Date.now() > armed) {
              armed = Date.now() + 5000;
              own.textContent = `Click again to make ${c.name} the owner`;
              window.setTimeout(() => {
                if (Date.now() > armed) own.textContent = "Make owner";
              }, 5100);
              return;
            }
            armed = 0;
            own.disabled = true;
            try {
              await http.adminSetOwner(c.id);
              say(`${c.name} is now the owner. You are still an admin, and you can now leave with /unpair in Telegram.`);
              await refresh();
            } catch (e) {
              fail(e);
              own.disabled = false;
            }
          });
          li.append(own);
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
    renderRoutes(ov);
    const w = ov.wearer;
    wearerState.textContent = !w || !w.paired
      ? "No phone is paired as the wearer's, so there is no wearer location."
      : `${w.name} is the wearer's phone. ` + (w.sharing ? `Sharing live location; last update ${ago(w.last_location_ago)}.` : "Not sharing live location right now.");
    wearerRemove.hidden = !w || !w.paired;

    accepting = ov.settings.accept_mock_events;
    switchEl.setAttribute("aria-checked", String(accepting));
    switchWordEl.textContent = accepting ? "On" : "Off";
  }

  function renderRoutes(ov: Overview): void {
    const r = ov.routes;
    routesBox.hidden = !ov.me.owner || !r;
    if (!r) return;
    routesAreOn = r.enabled;
    routesOn.setAttribute("aria-checked", String(r.enabled));
    routesWord.textContent = r.enabled ? "On" : "Off";
    routesState.textContent = !r.enabled
      ? "Off. Nothing is being kept."
      : !r.consent
        ? `On, but not recording: the wearer has not said yes yet. They press 1 in the setup guide, or send /learnroutes.${r.walks ? ` ${r.walks} walk${r.walks === 1 ? "" : "s"} kept.` : ""}`
        : `Recording, with ${r.consent_by ?? "the wearer"}'s yes. ${r.walks} walk${r.walks === 1 ? "" : "s"} kept (${r.needed} make a route familiar), ${r.familiar_cells} familiar squares, ${r.places} frequent place${r.places === 1 ? "" : "s"}.${r.has_sample ? " Includes sample walks." : ""}`;
    if (document.activeElement !== routesWalks) routesWalks.value = String(r.settings.familiar_walks);
    if (document.activeElement !== routesM) routesM.value = String(r.settings.depart_m);
    if (document.activeElement !== routesMin) routesMin.value = String(r.settings.depart_min);
    routesSample.disabled = !r.enabled;
    void http
      .routes()
      .then((data) => {
        const list = data?.places ?? [];
        const sig = JSON.stringify(list.map((p) => [p.id, p.label]));
        if (sig === placesShown || placesEl.contains(document.activeElement)) return; // not while someone is typing a name
        placesShown = sig;
        placesEl.replaceChildren(
          ...list.map((p) => {
            const li = el("li");
            const text = el("div", "grow");
            text.append(el("strong", "", p.label ?? "Frequent place"), el("small", "", `Stopped here on ${p.days} different days`));
            const input = el("input", "wide");
            input.type = "text";
            input.maxLength = 40;
            input.placeholder = "Name it, e.g. Home";
            input.value = p.label ?? "";
            input.setAttribute("aria-label", "Name for this place");
            const save = el("button", "primary save", "Save name");
            save.type = "button";
            save.addEventListener("click", async () => {
              save.disabled = true;
              try {
                await http.labelPlace(p.id, input.value);
                say(input.value.trim() ? `Named "${input.value.trim()}".` : "Name removed.");
                placesShown = "";
                tellMap();
                await refresh();
              } catch (e) {
                fail(e);
              }
              save.disabled = false;
            });
            li.append(text, input, save);
            return li;
          }),
        );
      })
      .catch(() => {});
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
    pairLinkEl.hidden = true;
    pairAnchor.textContent = "";
    wearerCodeEl.hidden = true;
    wearerCodeEl.textContent = "";
    wearerLinkEl.hidden = true;
    wearerAnchor.textContent = "";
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
      const ok = typeof r.link === "string" && r.link.startsWith("https://t.me/");
      pairLinkEl.hidden = !ok;
      if (ok) {
        pairAnchor.href = r.link!;
        pairAnchor.textContent = r.link!;
      }
      say("This is the new pair code, with a link that pairs a caregiver with one tap. It is shown once; the old one no longer works for new caregivers.");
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
      const ok = typeof r.link === "string" && r.link.startsWith("https://t.me/");
      wearerLinkEl.hidden = !ok;
      if (ok) {
        wearerAnchor.href = r.link!;
        wearerAnchor.textContent = r.link!;
      }
      say(`${ok ? "Open the link below on the wearer's phone and tap Start. Or on" : "On"} the wearer's phone, open the bot in Telegram, send /initialize, and type these 6 digits when asked: ${r.code}. It works once, for ${Math.round(r.expires_in / 60)} minutes.`);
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
  routesOn.addEventListener("click", async () => {
    try {
      await http.adminRoutes("settings", { enabled: !routesAreOn });
      say(routesAreOn ? "Route learning is off. What was kept stays until you delete it." : "Route learning is on. It starts recording when the wearer says yes.");
      tellMap();
      await refresh();
    } catch (e) {
      fail(e);
    }
  });
  routesSave.addEventListener("click", async () => {
    const body = { familiar_walks: Number(routesWalks.value), depart_m: Number(routesM.value), depart_min: Number(routesMin.value) };
    routesSave.disabled = true;
    try {
      await http.adminRoutes("settings", body);
      say(`Saved: a route is familiar after ${body.familiar_walks} walks; caregivers are told at ${body.depart_m} m away for ${body.depart_min} min.`);
      tellMap();
      await refresh();
    } catch (e) {
      fail(e);
    }
    routesSave.disabled = false;
  });
  routesSample.addEventListener("click", async () => {
    routesSample.disabled = true;
    try {
      await http.adminRoutes("sample");
      say("Four sample walks were added so you can see the map learn. Delete all route data removes them.");
      placesShown = "";
      tellMap();
      await refresh();
    } catch (e) {
      fail(e);
    }
    routesSample.disabled = false;
  });
  routesDelete.addEventListener("click", async () => {
    if (!deleteArmed || Date.now() > deleteArmed) {
      deleteArmed = Date.now() + 5000; // a second click within 5 seconds confirms: this cannot be undone
      routesDelete.textContent = "Click again to delete everything";
      window.setTimeout(() => {
        if (Date.now() > deleteArmed) routesDelete.textContent = "Delete all route data";
      }, 5100);
      return;
    }
    deleteArmed = 0;
    routesDelete.textContent = "Delete all route data";
    try {
      await http.adminRoutes("delete");
      say("All route data was deleted, and the wearer's yes was withdrawn.");
      placesShown = "";
      tellMap();
      await refresh();
    } catch (e) {
      fail(e);
    }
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
