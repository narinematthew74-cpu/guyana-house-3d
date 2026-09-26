import { describe, expect, it } from "vitest";
import { QueueFullError, RequestQueue, TtlCache } from "../ttlCache";

describe("TtlCache (server route caches)", () => {
  it("expires entries after the TTL", () => {
    let t = 0;
    const c = new TtlCache<string>(10, 1000, () => t);
    c.set("a", "A");
    t = 999;
    expect(c.get("a")).toBe("A");
    t = 1000;
    expect(c.get("a")).toBeUndefined();
    expect(c.size).toBe(0);
  });

  it("never holds more than maxEntries, evicting the least recently used", () => {
    const c = new TtlCache<number>(3, 60_000);
    for (let i = 0; i < 1000; i++) c.set(`k${i}`, i);
    expect(c.size).toBe(3);
    expect(c.get("k999")).toBe(999);
    const d = new TtlCache<number>(2, 60_000);
    d.set("a", 1);
    d.set("b", 2);
    d.get("a"); // a is now most recent
    d.set("c", 3);
    expect(d.get("a")).toBe(1);
    expect(d.get("b")).toBeUndefined();
  });

  it("rejects nonsense limits", () => {
    expect(() => new TtlCache(0, 1000)).toThrow();
    expect(() => new TtlCache(1, 0)).toThrow();
  });
});

describe("RequestQueue (upstream politeness)", () => {
  it("runs calls one at a time, in order", async () => {
    const q = new RequestQueue(10);
    const log: string[] = [];
    const job = (id: string) => q.run(async () => {
      log.push(`start ${id}`);
      await new Promise((r) => setTimeout(r, 5));
      log.push(`end ${id}`);
      return id;
    });
    const out = await Promise.all([job("a"), job("b"), job("c")]);
    expect(out).toEqual(["a", "b", "c"]);
    expect(log).toEqual(["start a", "end a", "start b", "end b", "start c", "end c"]);
    expect(q.size).toBe(0);
  });

  it("bounds the waiting line and recovers after failures", async () => {
    const q = new RequestQueue(2);
    const slow = () => q.run(() => new Promise((r) => setTimeout(() => r("ok"), 5)));
    const a = slow();
    const b = slow();
    await expect(slow()).rejects.toThrow(QueueFullError);
    expect(await a).toBe("ok");
    expect(await b).toBe("ok");
    await expect(q.run(() => Promise.reject(new Error("boom")))).rejects.toThrow("boom");
    expect(await q.run(async () => 42)).toBe(42);
    expect(q.size).toBe(0);
  });
});
