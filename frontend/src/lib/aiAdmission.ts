/** Bound inference memory and request volume on one serving process. */
export class AiAdmission {
  private active = 0;
  private attempts = new Map<string, number[]>();
  constructor(private readonly maxActive = 1, private readonly perHour = 10, private readonly now = Date.now) {}
  acquire(user: string): { ok: true; release: () => void } | { ok: false; status: number; message: string } {
    const now = this.now();
    for (const [id, dates] of this.attempts) {
      const recent = dates.filter((date) => date > now - 3600000);
      if (recent.length) this.attempts.set(id, recent); else this.attempts.delete(id);
    }
    const attempts = this.attempts.get(user) ?? [];
    if (attempts.length >= this.perHour) return { ok: false, status: 429, message: "Your hourly AI import limit has been reached. Try again later." };
    if (this.active >= this.maxActive) return { ok: false, status: 429, message: "The AI is processing another plan. Try again shortly." };
    this.active++;
    this.attempts.set(user, [...attempts, now]);
    let released = false;
    return { ok: true, release: () => { if (!released) { released = true; this.active--; } } };
  }
}
