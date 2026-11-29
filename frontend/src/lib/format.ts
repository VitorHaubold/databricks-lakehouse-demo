/** Small display helpers shared by the pages. No server imports: safe anywhere. */

export function formatTime(ms: number | string | null): string {
  if (ms === null) return "—";
  const iso = new Date(ms).toISOString();
  return `${iso.slice(0, 10)} ${iso.slice(11, 16)} UTC`;
}

export function formatDuration(start: number | null, end: number | null): string {
  if (start === null || end === null || end < start) return "—";
  const seconds = Math.round((end - start) / 1000);
  return seconds >= 60 ? `${Math.floor(seconds / 60)} min ${seconds % 60} s` : `${seconds} s`;
}

export function formatNumber(value: number | null, digits = 0): string {
  if (value === null) return "—";
  return value.toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

/** CSS class of a status chip for a job state or result. */
export function chipClass(state: string, result: string | null): string {
  if (result === "SUCCESS") return "ok";
  if (result !== null && result !== "") return "hi";
  if (state === "TERMINATED" || state === "INTERNAL_ERROR" || state === "SKIPPED") return "hi";
  return "run";
}

export function runLabel(state: string, result: string | null): string {
  return (result ?? state).toLowerCase().replaceAll("_", " ");
}
