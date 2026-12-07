// Run with: node --test src/lib/outreach.test.ts
import { test } from "node:test";
import assert from "node:assert/strict";
import { fillTemplate, inDays, missingPlaceholders, waDigits, waLink } from "./outreach.ts";

test("placeholders are filled, empty ones stay visible", () => {
  const t = "Hello {business} team, I'm {my_name}: {example_link}";
  const out = fillTemplate(t, { business: "Fade Barbers", my_name: "  ", example_link: "https://x.example/site" });
  assert.equal(out, "Hello Fade Barbers team, I'm {my_name}: https://x.example/site");
  assert.deepEqual(missingPlaceholders(out), ["my_name"]);
  assert.equal(fillTemplate("{price} {city}", { city: "Lyon" }), "{price} Lyon");
});

test("WhatsApp numbers are international digits", () => {
  assert.equal(waDigits("+33 6 12 34 56 78"), "33612345678");
  assert.equal(waDigits("0041 79 123 45 67"), "41791234567");
  assert.equal(waDigits("06 12"), null);
  assert.equal(waDigits(""), null);
});

test("the link carries the encoded text", () => {
  assert.equal(waLink("33612345678", "Bonjour & à bientôt\n?"), "https://wa.me/33612345678?text=Bonjour%20%26%20%C3%A0%20bient%C3%B4t%0A%3F");
});

test("follow-up dates are local calendar days", () => {
  assert.equal(inDays(3, new Date(2026, 11, 30, 23, 30)), "2027-01-02");
});
