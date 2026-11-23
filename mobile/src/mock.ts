// Synthetic wearer. Same loop as alerts/fake_device.py so the two mock sources agree.
// A "fix" follows docs/PROTOCOL.md section 6.2.
export interface Fix {
  v: 1;
  ts: number; // ms since the Unix epoch, set by the receiver
  lat: number;
  lon: number;
  accuracy_m: number | null;
  battery: number | null; // 0-100
  source: "gps" | "mock";
}

export const ROUTE: [number, number][] = [
  [14.597, 121.0338],
  [14.5976, 121.0344],
  [14.5983, 121.0341],
  [14.5979, 121.0333],
  [14.597, 121.0338],
];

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
