import "server-only";

const entries = new Map<string, { expiresAt: number; value: unknown }>();

/** Return the cached value for `key`, or load it and keep it for `ttlMs`. Failures are not cached. */
export async function cached<T>(key: string, ttlMs: number, load: () => Promise<T>): Promise<T> {
  const hit = entries.get(key);
  if (hit && hit.expiresAt > Date.now()) return hit.value as T;
  const value = await load();
  entries.set(key, { expiresAt: Date.now() + ttlMs, value });
  return value;
}
