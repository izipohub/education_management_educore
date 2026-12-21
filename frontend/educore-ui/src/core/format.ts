/** Dates as the university reads them: DD-MM-YYYY (AGENT.md 9) */
export function formatDate(value: string | null | undefined): string {
  if (!value) return "";
  const [date] = value.split(" ");
  const [year, month, day] = (date ?? "").split("-");
  return year && month && day ? `${day}-${month}-${year}` : value;
}

/** "2027-02-01" → a local Date at midnight (not UTC, which would shift the day in some time zones) */
export function fromIsoDate(value: string): Date {
  const [year, month, day] = value.split("-").map(Number);
  return new Date(year ?? 1970, (month ?? 1) - 1, day ?? 1);
}

/** a Date → "2027-02-01", from its local calendar day */
export function toIsoDate(date: Date): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

let zone: string | undefined;

/** The university's time zone, from the session: "today" is its day, wherever the browser is */
export function setTimeZone(timeZone: string | null | undefined) {
  try {
    if (timeZone) new Intl.DateTimeFormat("en", { timeZone });
    zone = timeZone || undefined;
  } catch {
    zone = undefined; // a name the browser does not know: its own zone
  }
}

/** Today's date at the university, "2027-02-01" */
export function todayIso(now: Date = new Date()): string {
  const parts = new Intl.DateTimeFormat("en-CA", { timeZone: zone, year: "numeric", month: "2-digit", day: "2-digit" }).formatToParts(now);
  const part = (type: string) => parts.find((p) => p.type === type)?.value ?? "";
  return `${part("year")}-${part("month")}-${part("day")}`;
}

/** Today at the university, as a local Date at midnight (for date pickers) */
export function today(): Date {
  return fromIsoDate(todayIso());
}

/** "2027-02-01" moved by a number of days, by the calendar (no time zone involved) */
export function addDaysIso(value: string, days: number): string {
  const d = fromIsoDate(value);
  d.setDate(d.getDate() + days);
  return toIsoDate(d);
}

const NUMBER = new Intl.NumberFormat("en", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

let qualifications = { name: "NQF", top: 10 };

/** The country's qualifications framework: its short name (NQF, NCQF, ZQF) and its highest level */
export function setFramework(framework: { name?: string; top?: number } | null | undefined) {
  if (framework?.name) qualifications = { name: framework.name, top: framework.top || 10 };
}
export const framework = () => qualifications.name;
export const frameworkTop = () => qualifications.top;

let money = { code: "NAD", symbol: "N$" };

/** The university's currency, from the session (the default company's currency) */
export function setCurrency(currency: { code: string; symbol: string } | null | undefined) {
  if (currency?.code) money = { code: currency.code, symbol: currency.symbol || currency.code };
}
export const moneySymbol = () => money.symbol;
export const moneyCode = () => money.code;

/** An amount in the university's currency: "N$ 33,400.00" (AGENT.md 9) */
export function formatMoney(value: number | null | undefined): string {
  return value === null || value === undefined ? "" : `${money.symbol} ${NUMBER.format(value)}`;
}

/** A headline amount, short: N$ 104.7K, N$ 1.2M */
export function formatMoneyCompact(value: number | null | undefined): string {
  if (value === null || value === undefined) return "";
  return `${money.symbol} ${new Intl.NumberFormat("en", { notation: "compact", maximumFractionDigits: 1 }).format(value)}`;
}

/** "registry-officer.osh@educore.localhost" → "registry-officer.osh" */
export function shortUser(user: string | null | undefined): string {
  return user ? user.replace(/@.*$/, "") : "";
}
