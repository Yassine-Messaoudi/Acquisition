// WhatsApp message helpers. Nothing is sent by the app: these build the text and the wa.me link the owner opens.

export type Values = { business: string; city: string; example_link: string; my_name: string };

/** Fill {business}, {city}, {example_link} and {my_name}; an empty value leaves the placeholder visible so it is noticed. */
export function fillTemplate(body: string, v: Partial<Values>): string {
  return body.replace(/\{(business|city|example_link|my_name)\}/g, (m, k: keyof Values) => (v[k] && v[k]!.trim() ? v[k]!.trim() : m));
}

/** Placeholders still unfilled in a message. */
export function missingPlaceholders(text: string): string[] {
  return [...new Set([...text.matchAll(/\{(business|city|example_link|my_name)\}/g)].map((m) => m[1]))];
}

/** Digits only, as wa.me expects (international, no "+" or leading zeros). Null when it cannot be a phone number. */
export function waDigits(raw: string): string | null {
  const d = raw.replace(/\D/g, "").replace(/^00/, "");
  return /^[1-9]\d{7,14}$/.test(d) ? d : null;
}

export function waLink(digits: string, text: string): string {
  return `https://wa.me/${digits}?text=${encodeURIComponent(text)}`;
}

/** Date `days` from today as YYYY-MM-DD in local time. */
export function inDays(days: number, from = new Date()): string {
  const d = new Date(from.getFullYear(), from.getMonth(), from.getDate() + days);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}
