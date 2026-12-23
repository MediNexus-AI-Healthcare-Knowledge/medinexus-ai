const DATE_TIME = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });
const WHOLE = new Intl.NumberFormat();

/** In the time zone of the computer. */
export const dateTime = (iso: string) => DATE_TIME.format(new Date(iso));

export const number = (value: number) => WHOLE.format(value);

export function duration(ms: number | null): string {
  if (ms === null) return "No data";
  return ms < 1000 ? `${ms} ms` : `${(ms / 1000).toFixed(1)} s`;
}

export function percent(part: number, whole: number): string {
  return whole === 0 ? "No data" : `${Math.round((100 * part) / whole)}%`;
}

/** "needs_information" becomes "Needs information". */
export function words(value: string): string {
  const text = value.replace(/[._]/g, " ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}
