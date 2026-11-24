"""Familiar routes: pattern-based route recognition from repeated walks (docs/SPEC.md, the familiar routes add-on).

Privacy comes first, because this keeps where a person walks:
  * The owner's switch starts ON (PATHGUIDE_ROUTE_LEARNING=false starts it off), but nothing is recorded until the wearer
    says yes (a button in the setup guide, or `/learnroutes` from their paired phone).
  * It keeps no raw trail. A walk is stored as the set of ~28 m grid cells it crossed and the DAY it happened
    (no times, no exact coordinates). Walks and stops older than RETENTION_DAYS are deleted.
  * The wearer (`/forgetroutes`) or the owner can delete everything at any time.
Only positions from the wearer's phone or a GPS band are recorded. Simulated (mock) positions are only checked
against the learned routes, never recorded.

"Familiar" means a cell, or a cell next to it, was crossed by at least `familiar_walks` different walks.
A "departure" is being outside every familiar cell for `depart_min` minutes while at least `depart_m` metres from
the nearest familiar cell. It raises one alert, and is re-armed after the wearer is back on a familiar route for a minute.
"""

import hashlib
import json
import math
import os
import time
from pathlib import Path

CELL_DEG = 0.00025          # about 28 m
CELL_M = 28
WALK_GAP_SEC = 600          # no position for 10 minutes ends a walk
MIN_WALK_CELLS = 5          # a "walk" shorter than this (a phone lying on a desk) is not kept
DWELL_SEC = 300             # staying within DWELL_RADIUS_M for 5 minutes is a stop
DWELL_RADIUS_M = 50
REARM_SEC = 60
RETENTION_DAYS = 30
MAX_DRAWN_CELLS = 2000

DEFAULT_SETTINGS = {"familiar_walks": 3, "depart_m": 150, "depart_min": 2}
LIMITS = {"familiar_walks": (2, 20), "depart_m": (50, 5000), "depart_min": (0, 60)}


def cell_of(lat, lon):
    return (math.floor(lat / CELL_DEG), math.floor(lon / CELL_DEG))


def center(cell):
    return ((cell[0] + 0.5) * CELL_DEG, (cell[1] + 0.5) * CELL_DEG)


def meters(a, b):
    dlat = (a[0] - b[0]) * 111320.0
    dlon = (a[1] - b[1]) * 111320.0 * math.cos(math.radians((a[0] + b[0]) / 2))
    return math.hypot(dlat, dlon)


def around(cell):
    return [(cell[0] + i, cell[1] + j) for i in (-1, 0, 1) for j in (-1, 0, 1)]


def day_of(ts):
    return time.strftime("%Y-%m-%d", time.localtime(ts))


def valid_setting(name, value):
    low, high = LIMITS[name]
    return isinstance(value, int) and not isinstance(value, bool) and low <= value <= high


class RouteLearner:
    def __init__(self, path=None, enabled=True):
        self.path = Path(path) if path else None
        self.enabled = bool(enabled)   # the owner's switch starts on (a saved choice wins); nothing is recorded until the wearer says yes
        self.consent = None            # {"by": first name, "day": "YYYY-MM-DD"} once the wearer has said yes
        self.settings = dict(DEFAULT_SETTINGS)
        self.walks = []                # {"day", "cells": [[i, j], ...], "source": "phone" | "gps" | "sample"}
        self.stops = []                # {"day", "cell": [i, j]}
        self.labels = {}               # place id -> text a guardian typed
        self._fam = None               # cached familiar cells
        self.cur = None                # the walk in progress (memory only until it ends)
        self.dwell = None
        self.off = {"since": None, "alerted": False, "back_since": None}
        self.load()

    # ---------- storage ----------
    def load(self):
        if not self.path:
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (FileNotFoundError, ValueError, OSError):
            return
        if not isinstance(data, dict):
            return
        if isinstance(data.get("enabled"), bool):   # a saved choice wins over the default
            self.enabled = data["enabled"]
        consent = data.get("consent")
        self.consent = consent if isinstance(consent, dict) and isinstance(consent.get("by"), str) else None
        for name in LIMITS:
            if valid_setting(name, (data.get("settings") or {}).get(name)):
                self.settings[name] = data["settings"][name]
        self.walks = [w for w in data.get("walks", []) if isinstance(w, dict) and isinstance(w.get("cells"), list) and isinstance(w.get("day"), str)]
        self.stops = [s for s in data.get("stops", []) if isinstance(s, dict) and isinstance(s.get("cell"), list) and isinstance(s.get("day"), str)]
        labels = data.get("labels")
        self.labels = {k: v for k, v in labels.items() if isinstance(k, str) and isinstance(v, str)} if isinstance(labels, dict) else {}
        self.prune()

    def save(self):
        if not self.path:
            return True
        try:
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"v": 1, "enabled": self.enabled, "consent": self.consent, "settings": self.settings,
                                       "walks": self.walks, "stops": self.stops, "labels": self.labels}), encoding="utf-8")
            os.replace(tmp, self.path)
            return True
        except OSError:
            return False

    def prune(self, today=None):
        oldest = day_of((today or time.time()) - RETENTION_DAYS * 86400)
        self.walks = [w for w in self.walks if w["day"] >= oldest]
        self.stops = [s for s in self.stops if s["day"] >= oldest]
        self._fam = None

    # ---------- switches ----------
    @property
    def recording(self):
        return self.enabled and self.consent is not None

    def set_enabled(self, value):
        self.enabled = bool(value)
        if not self.enabled:
            self._abandon_walk()
        return self.save()

    def give_consent(self, name):
        self.consent = {"by": str(name)[:80], "day": day_of(time.time())}
        return self.save()

    def set_setting(self, name, value):
        self.settings[name] = value
        self._fam = None
        return self.save()

    def delete_all(self):
        """Forget everything and withdraw the wearer's yes."""
        self.consent = None
        self.walks, self.stops, self.labels = [], [], {}
        self._fam = None
        self._abandon_walk()
        return self.save()

    def _abandon_walk(self):
        self.cur = self.dwell = None
        self.off = {"since": None, "alerted": False, "back_since": None}

    # ---------- what a position does ----------
    def observe(self, lat, lon, ts, source):
        """A new position. Returns an alert dict ({meters, minutes}) when a departure has been sustained, else None."""
        if not self.enabled:
            return None
        cell, pos = cell_of(lat, lon), (lat, lon)
        if self.recording and source in ("phone", "gps"):
            self._record(cell, pos, ts, source)
        return self._departure(cell, pos, ts)

    def _record(self, cell, pos, ts, source):
        if self.cur and ts - self.cur["last"] > WALK_GAP_SEC:
            self._finish_walk()
        if self.cur is None:
            self.cur = {"cells": [], "set": set(), "last": ts, "source": source, "day": day_of(ts)}
        cur = self.cur
        if cell not in cur["set"]:
            cur["set"].add(cell)
            cur["cells"].append(cell)
        cur["last"] = ts
        d = self.dwell
        if d is None or meters(d["pos"], pos) > DWELL_RADIUS_M:
            self.dwell = {"pos": pos, "since": ts, "done": False}
        elif not d["done"] and ts - d["since"] >= DWELL_SEC:
            d["done"] = True
            self.stops.append({"day": day_of(ts), "cell": list(cell_of(*pos))})

    def _finish_walk(self):
        cur, self.cur, self.dwell = self.cur, None, None
        if cur and len(cur["cells"]) >= MIN_WALK_CELLS:
            self.walks.append({"day": cur["day"], "cells": [list(c) for c in cur["cells"]], "source": cur["source"]})
        self.prune()
        self.save()

    def tick(self, now=None):
        """Called by the watchdog: a walk with no new position for 10 minutes has ended."""
        now = now or time.time()
        if self.cur and now - self.cur["last"] > WALK_GAP_SEC:
            self._finish_walk()

    # ---------- what is familiar ----------
    def coverage(self):
        cover = {}
        for w in self.walks:
            seen = set()
            for c in w["cells"]:
                seen.update(around((c[0], c[1])))
            for c in seen:
                cover[c] = cover.get(c, 0) + 1
        return cover

    def familiar(self):
        if self._fam is None:
            need = self.settings["familiar_walks"]
            self._fam = {c for c, n in self.coverage().items() if n >= need}
        return self._fam

    def core(self):
        """The cells actually walked on that are familiar: what the map draws."""
        fam = self.familiar()
        walked = {(c[0], c[1]) for w in self.walks for c in w["cells"]}
        return sorted(walked & fam)

    def ready(self):
        return len(self.walks) >= self.settings["familiar_walks"]

    def _departure(self, cell, pos, ts):
        off = self.off
        if not self.ready():
            self.off = {"since": None, "alerted": False, "back_since": None}
            return None
        fam = self.familiar()
        if cell in fam:
            off["since"] = None
            if off["alerted"]:
                off["back_since"] = off["back_since"] if off["back_since"] is not None else ts
                if ts - off["back_since"] >= REARM_SEC:
                    off["alerted"], off["back_since"] = False, None
            return None
        off["back_since"] = None
        if off["since"] is None:
            off["since"] = ts
        if off["alerted"] or not fam:
            return None
        dist = min(meters(pos, center(c)) for c in fam)
        if ts - off["since"] >= self.settings["depart_min"] * 60 and dist >= self.settings["depart_m"]:
            off["alerted"] = True
            return {"meters": int(dist), "minutes": int((ts - off["since"]) // 60)}
        return None

    # ---------- places ----------
    @staticmethod
    def _place_id(block):
        return hashlib.sha256(f"place:{block[0]}:{block[1]}".encode()).hexdigest()[:8]

    def places(self):
        """Frequent places: stops of 5 minutes or more on at least two different days, within about 56 m of each other."""
        blocks = {}
        for s in self.stops:
            block = (s["cell"][0] // 2, s["cell"][1] // 2)
            blocks.setdefault(block, set()).add(s["day"])
        out = []
        for block, days in blocks.items():
            if len(days) >= 2:
                pid = self._place_id(block)
                out.append({"id": pid, "lat": (block[0] * 2 + 1) * CELL_DEG, "lon": (block[1] * 2 + 1) * CELL_DEG,
                            "days": len(days), "label": self.labels.get(pid)})
        return sorted(out, key=lambda p: -p["days"])

    def label_place(self, place_id, text):
        """Name a frequent place (a guardian's call). Empty text removes the name. Returns False for an unknown place."""
        if not any(p["id"] == place_id for p in self.places()):
            return False
        text = "".join(ch for ch in str(text) if ch.isprintable()).strip()[:40]
        if text:
            self.labels[place_id] = text
        else:
            self.labels.pop(place_id, None)
        self.save()
        return True

    # ---------- what the app and the admin page see ----------
    def public(self):
        """For the guardian app: the familiar corridor and the frequent places. Nothing here is a trail or a time."""
        if not self.enabled:
            return {"v": 1, "enabled": False, "cells": [], "places": [], "cell_m": CELL_M}
        core = self.core()[:MAX_DRAWN_CELLS] if self.ready() else []
        return {"v": 1, "enabled": True, "cells": [[round(center(c)[0], 6), round(center(c)[1], 6)] for c in core],
                "places": self.places(), "cell_m": CELL_M}

    def status(self):
        return {"enabled": self.enabled, "consent": self.consent is not None, "consent_by": self.consent["by"] if self.consent else None,
                "recording": self.recording, "walks": len(self.walks), "needed": self.settings["familiar_walks"],
                "familiar_cells": len(self.core()) if self.ready() else 0, "places": len(self.places()),
                "has_sample": any(w.get("source") == "sample" for w in self.walks), "settings": dict(self.settings),
                "retention_days": RETENTION_DAYS}

    # ---------- a demo: labelled sample walks (SPEC: replay sample walks) ----------
    def load_sample(self, points, today=None):
        """Add four sample walks along a route (a list of [lat, lon]), on different days, with a stop at its start on three of them.
        Returns the number of walks added, or 0 if the route is too short."""
        if len(points) < 12:
            return 0
        today = today or time.time()
        added = 0
        for k in range(4):
            day = day_of(today - (k + 1) * 86400)
            jitter = ((k * 37) % 5 - 2) * 0.00002   # a few metres of difference between walks, like real GPS
            cells = []
            for lat, lon in points:
                c = list(cell_of(lat + jitter, lon - jitter))
                if c not in cells:
                    cells.append(c)
            self.walks.append({"day": day, "cells": cells, "source": "sample"})
            if k < 3:
                self.stops.append({"day": day, "cell": list(cell_of(points[0][0], points[0][1]))})
            added += 1
        self._fam = None
        self.prune()
        self.save()
        return added
