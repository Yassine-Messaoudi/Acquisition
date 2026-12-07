// Contact priority: which businesses from a map search to check and contact first.
// Plain rules over the OpenStreetMap facts the search returned. No AI, no API, nothing leaves the browser.
// It ranks who is worth checking first; it is not a probability that anyone will buy.

export type ScoreInput = {
  website_class: string;          // none | social | listed | unknown
  phone: string | null;
  mobile?: string | null;         // a separate mobile number, when OpenStreetMap has one
  email: string | null;
  opening_hours: string | null;
  address: string | null;
  postal_code: string | null;
  city: string | null;
  country: string;
  prospect_id: string | null;
};
export type Reason = { label: string; points: number };
export type Priority = { score: number; tier: "high" | "medium" | "low"; reasons: Reason[]; whatsapp: string | null; added: boolean };

// Mobile number prefixes after the country code (national significant number), per country the map offers.
const CC: Record<string, string> = {
  CH: "41", FR: "33", DE: "49", AT: "43", BE: "32", NL: "31", LU: "352", IT: "39", ES: "34", PT: "351",
  GB: "44", IE: "353", MA: "212", TN: "216", DZ: "213",
};
const MOBILE: Record<string, RegExp> = {
  CH: /^7[5-9]/, FR: /^[67]/, DE: /^1[5-7]/, AT: /^6[5-9]/, BE: /^4[5-9]/, NL: /^6/, LU: /^6/, IT: /^3/,
  ES: /^(6|7[1-4])/, PT: /^9/, GB: /^7[1-57-9]/, IE: /^8[3-9]/, MA: /^[67]/, TN: /^[2459]/, DZ: /^[567]/,
};

/** A phone number as international digits ("41791234567"), or null when it cannot be read. */
export function toInternational(raw: string, country: string): string | null {
  let s = raw.trim().replace(/\(0\)/g, "").replace(/[\s.\-/()]/g, "");
  if (s.startsWith("00")) s = "+" + s.slice(2);
  if (s.startsWith("+")) s = s.slice(1);
  else {
    const cc = CC[country];
    if (!cc) return null;
    s = cc + (country === "IT" ? s : s.replace(/^0/, ""));  // Italian numbers keep their leading 0
  }
  return /^\d{8,15}$/.test(s) ? s : null;
}

/** The international digits of the first mobile number in a phone field (OpenStreetMap separates several with ";"). */
export function mobileNumber(raw: string | null | undefined, country: string): string | null {
  if (!raw) return null;
  for (const part of raw.split(/[;,]/)) {
    const n = toInternational(part, country);
    if (!n) continue;
    // Read the number with the rules of the country its code belongs to (a French mobile listed for a Swiss shop stays French).
    const owner = Object.keys(CC).filter((k) => n.startsWith(CC[k])).sort((a, b) => CC[b].length - CC[a].length)[0];
    if (owner && MOBILE[owner].test(n.slice(CC[owner].length))) return n;
  }
  return null;
}

const WEBSITE_POINTS: Record<string, Reason> = {
  none: { label: "No website listed", points: 40 },
  social: { label: "Only a social or booking page", points: 40 },
  unknown: { label: "Website not checked yet", points: 15 },
};

export function contactPriority(p: ScoreInput): Priority {
  const reasons: Reason[] = [];
  const web = WEBSITE_POINTS[p.website_class];
  if (web) reasons.push(web);

  const whatsapp = mobileNumber(p.mobile, p.country) || mobileNumber(p.phone, p.country);
  if (whatsapp) reasons.push({ label: "Mobile number (likely on WhatsApp)", points: 25 });
  else if (p.phone) reasons.push({ label: "Landline phone only", points: 10 });

  if (p.email) reasons.push({ label: "Email address listed", points: 15 });
  if (p.opening_hours) reasons.push({ label: "Opening hours listed (an active shop)", points: 12 });
  if (p.address && (p.postal_code || p.city)) reasons.push({ label: "Full street address", points: 8 });

  let score = reasons.reduce((s, r) => s + r.points, 0);
  if (p.website_class === "listed") {
    // A business that already has a site is not a target: its other facts count for a quarter.
    reasons.unshift({ label: "Has a website listed: low priority", points: 0 });
    score = Math.round(score * 0.25);
  }
  if (!p.phone && !p.mobile && !p.email) reasons.push({ label: "No phone or email: no direct way to reach them", points: 0 });
  score = Math.min(100, score);
  const tier = score >= 70 ? "high" : score >= 45 ? "medium" : "low";
  return { score, tier, reasons, whatsapp, added: !!p.prospect_id };
}
