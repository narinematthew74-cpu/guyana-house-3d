/**
 * A small in-memory cache for the server routes (geocode, OSM context,
 * elevation tiles): entries expire after `ttlMs`, and at most `maxEntries`
 * are kept (least recently used evicted first), so memory stays bounded on a
 * long-running server however many distinct requests arrive.
 */
export class TtlCache<V> {
  private readonly map = new Map<string, { at: number; value: V }>();

  constructor(
    readonly maxEntries: number,
    readonly ttlMs: number,
    private readonly now: () => number = Date.now,
  ) {
    if (!(maxEntries >= 1) || !(ttlMs > 0)) throw new Error("TtlCache needs maxEntries >= 1 and ttlMs > 0");
  }

  get(key: string): V | undefined {
    const hit = this.map.get(key);
    if (!hit) return undefined;
    if (this.now() - hit.at >= this.ttlMs) {
      this.map.delete(key);
      return undefined;
    }
    // Refresh recency (Map keeps insertion order).
    this.map.delete(key);
    this.map.set(key, hit);
    return hit.value;
  }

  set(key: string, value: V): void {
    this.map.delete(key);
    this.map.set(key, { at: this.now(), value });
    while (this.map.size > this.maxEntries) this.map.delete(this.map.keys().next().value!);
  }

  get size(): number {
    return this.map.size;
  }
}

/**
 * Serialises upstream calls (one at a time, optionally spaced) with a bounded
 * waiting line: when `maxPending` calls are already queued, `run` rejects
 * with `QueueFullError` instead of queueing without limit.
 */
export class RequestQueue {
  private tail: Promise<unknown> = Promise.resolve();
  private pending = 0;
  private last = 0;

  constructor(
    readonly maxPending: number,
    readonly minIntervalMs = 0,
  ) {}

  run<T>(fn: () => Promise<T>): Promise<T> {
    if (this.pending >= this.maxPending) return Promise.reject(new QueueFullError());
    this.pending++;
    const job = this.tail.then(async () => {
      const wait = this.last + this.minIntervalMs - Date.now();
      if (wait > 0) await new Promise((r) => setTimeout(r, wait));
      this.last = Date.now();
      return fn();
    });
    const done = job.finally(() => {
      this.pending--;
    });
    this.tail = done.catch(() => undefined);
    return done;
  }

  get size(): number {
    return this.pending;
  }
}

export class QueueFullError extends Error {
  constructor() {
    super("too many requests are waiting — try again shortly");
    this.name = "QueueFullError";
  }
}
