// Synthetic wearer. Same loop as alerts/fake_device.py so the two mock sources agree.
// A "fix" follows docs/PROTOCOL.md section 6.2.
export interface Fix {
  v: 1;
  ts: number; // ms since the Unix epoch, set by the receiver
  lat: number;
  lon: number;
  accuracy_m: number | null;
  battery: number | null; // 0-100
  source: "gps" | "mock" | "phone";
}

// Street-following loop shared with alerts/fake_device.py (regenerate: tools/mock-route/fetch_route.py).
import routeData from "../../tools/mock-route/route.json";

export const ROUTE = routeData.points as [number, number][];

const WALK_SPEED_MPS = 1.2;

function meters(a: [number, number], b: [number, number]): number {
  const dlat = (b[0] - a[0]) * 111_320;
  const dlon = (b[1] - a[1]) * 111_320 * Math.cos((a[0] * Math.PI) / 180);
  return Math.hypot(dlat, dlon);
}

export class MockWalker {
  private seg = 0;
  private t = 0;
  private battery = 100;

  setBattery(pct: number): void {
    this.battery = pct;
  }

  step(seconds: number): Fix {
    let remaining = WALK_SPEED_MPS * seconds;
    for (;;) {
      const a = ROUTE[this.seg];
      const b = ROUTE[this.seg + 1];
      const len = meters(a, b);
      const left = len * (1 - this.t);
      if (remaining < left) {
        this.t += remaining / len;
        break;
      }
      remaining -= left;
      this.seg = (this.seg + 1) % (ROUTE.length - 1);
      this.t = 0;
    }
    const a = ROUTE[this.seg];
    const b = ROUTE[this.seg + 1];
    this.battery = Math.max(5, this.battery - 0.02 * seconds);
    return {
      v: 1,
      ts: Date.now(),
      lat: a[0] + (b[0] - a[0]) * this.t,
      lon: a[1] + (b[1] - a[1]) * this.t,
      accuracy_m: null,
      battery: Math.round(this.battery),
      source: "mock",
    };
  }
}
