import { expect, it } from "vitest";
import { AiAdmission } from "../aiAdmission";

it("limits parallel inference and releases its slot only once", () => {
  const limiter = new AiAdmission(1, 10);
  const first = limiter.acquire("a");
  expect(first.ok).toBe(true);
  expect(limiter.acquire("b")).toMatchObject({ ok: false, status: 429 });
  if (first.ok) { first.release(); first.release(); }
  const second = limiter.acquire("b");
  expect(second.ok).toBe(true);
  expect(limiter.acquire("c").ok).toBe(false);
});

it("keeps hourly quotas per user and expires them", () => {
  let now = 0;
  const limiter = new AiAdmission(1, 1, () => now);
  const first = limiter.acquire("a");
  if (first.ok) first.release();
  expect(limiter.acquire("a").ok).toBe(false);
  const other = limiter.acquire("b");
  expect(other.ok).toBe(true);
  if (other.ok) other.release();
  now = 3600001;
  expect(limiter.acquire("a").ok).toBe(true);
});
