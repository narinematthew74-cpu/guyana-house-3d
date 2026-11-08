import type { KeyValueStore } from './projectRepository';

export async function desktopRequest<T>(kind: string, options: RequestInit = {}, params: Record<string, string> = {}): Promise<T> {
  const response = await fetch(`/api/desktop?${new URLSearchParams({ kind, ...params })}`, { ...options, cache: 'no-store' });
  if (!response.ok) {
    let message = `Local storage failed (${response.status})`;
    try { const reply = await response.json(); if (reply.error) message = reply.error; } catch {}
    throw new Error(message);
  }
  return response.json() as Promise<T>;
}
/** Synchronous presentation preferences, with acknowledged disk writes before close. */
export class DesktopSettingsStore implements KeyValueStore {
  private values: Record<string, string>;
  private tail: Promise<unknown> = Promise.resolve();
  private failure: Error | null = null;
  constructor(initial: Record<string, string>) { this.values = { ...initial }; }
  getItem(key: string): string | null { return this.values[key] ?? null; }
  setItem(key: string, value: string) { this.values[key] = value; this.persist(); }
  removeItem(key: string) { delete this.values[key]; this.persist(); }
  get length() { return Object.keys(this.values).length; }
  key(index: number) { return Object.keys(this.values)[index] ?? null; }
  private persist() {
    const snapshot = JSON.stringify(this.values);
    this.tail = this.tail.then(() => desktopRequest('settings', { method: 'PUT', body: snapshot }))
      .then(() => { this.failure = null; }, (e: Error) => { this.failure = e; });
  }
  async flush() { await this.tail; if (this.failure) { this.persist(); await this.tail; } if (this.failure) throw this.failure; }
}
let settings: DesktopSettingsStore | null = null;
const closeHandlers = new Set<() => Promise<void>>();
const writes = new Map<string, { promise: Promise<unknown>; retry: () => Promise<unknown>; failed: boolean }>();
/** Include writes started by a page that has since unmounted in the close barrier. */
export function trackDesktopWrite<T>(key: string, operation: () => Promise<T>): Promise<T> {
  const entry = { promise: Promise.resolve() as Promise<unknown>, retry: operation, failed: false };
  const promise = operation().then(value => { if (writes.get(key) === entry) writes.delete(key); return value; }, error => { entry.failed = true; throw error; });
  entry.promise = promise;
  writes.set(key, entry);
  return promise;
}
export function desktopSettings(): DesktopSettingsStore | null { return settings; }
export async function initializeDesktop() { settings = new DesktopSettingsStore(await desktopRequest<Record<string, string>>('settings')); }
export function registerDesktopFlush(handler: () => Promise<void>): () => void {
  closeHandlers.add(handler);
  return () => { closeHandlers.delete(handler); };
}
export async function flushDesktop() {
  for (const handler of closeHandlers) await handler();
  const pending = [...writes.values()];
  await Promise.allSettled(pending.map(w => w.promise));
  for (const [key, write] of writes) {
    if (write.failed) await trackDesktopWrite(key, write.retry);
    else await write.promise;
  }
  await settings?.flush();
}
