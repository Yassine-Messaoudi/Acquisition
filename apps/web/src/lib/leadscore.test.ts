// Run with: node --test src/lib/leadscore.test.ts   (Node 22.6+ runs TypeScript directly)
import { test } from "node:test";
import assert from "node:assert/strict";
import { contactPriority, mobileNumber, toInternational } from "./leadscore.ts";

const base = { website_class: "none", phone: null, mobile: null, email: null, opening_hours: null, address: null,
  postal_code: null, city: null, country: "CH", prospect_id: null };

test("numbers become international digits", () => {
  assert.equal(toInternational("+41 79 123 45 67", "CH"), "41791234567");
  assert.equal(toInternational("079 123 45 67", "CH"), "41791234567");
  assert.equal(toInternational("0041 (0)79 123 45 67", "CH"), "41791234567");
  assert.equal(toInternational("06 12 34 56 78", "FR"), "33612345678");
  assert.equal(toInternational("06 1234 5678", "IT"), "390612345678");   // Italian landline keeps its 0
  assert.equal(toInternational("abc", "CH"), null);
});

test("mobile numbers are told from landlines, per country", () => {
  assert.equal(mobileNumber("+41 79 123 45 67", "CH"), "41791234567");
  assert.equal(mobileNumber("+41 44 123 45 67", "CH"), null);
  assert.equal(mobileNumber("07 12 34 56 78", "FR"), "33712345678");
  assert.equal(mobileNumber("01 23 45 67 89", "FR"), null);
  assert.equal(mobileNumber("0170 1234567", "DE"), "491701234567");
  assert.equal(mobileNumber("030 1234567", "DE"), null);
  assert.equal(mobileNumber("347 123 4567", "IT"), "393471234567");
  assert.equal(mobileNumber("07700 900123", "GB"), "447700900123");
  assert.equal(mobileNumber("+41 44 000 00 01; +41 78 000 00 02", "CH"), "41780000002");
  assert.equal(mobileNumber("+33 6 12 34 56 78", "CH"), "33612345678");  // a French mobile on a Swiss shop
});

test("the best lead has no website and every way to reach it", () => {
  const p = contactPriority({ ...base, phone: "079 123 45 67", email: "x@shop.example", opening_hours: "Mo-Sa 09:00-18:00",
    address: "Teststrasse 1", postal_code: "8001" });
  assert.equal(p.score, 100);
  assert.equal(p.tier, "high");
  assert.equal(p.whatsapp, "41791234567");
});

test("a separate mobile field is used for WhatsApp", () => {
  const p = contactPriority({ ...base, phone: "044 123 45 67", mobile: "078 000 00 02" });
  assert.equal(p.whatsapp, "41780000002");
  assert.equal(p.score, 65);
});

test("a landline-only shop ranks below a mobile one", () => {
  const land = contactPriority({ ...base, phone: "044 123 45 67" });
  const mob = contactPriority({ ...base, phone: "079 123 45 67" });
  assert.ok(mob.score > land.score);
  assert.equal(land.whatsapp, null);
});

test("a shop with a website stays low whatever else it has", () => {
  const p = contactPriority({ ...base, website_class: "listed", phone: "079 123 45 67", email: "x@shop.example",
    opening_hours: "Mo-Fr", address: "A 1", city: "Zürich" });
  assert.ok(p.score <= 15, String(p.score));
  assert.equal(p.tier, "low");
  assert.match(p.reasons[0].label, /Has a website/);
});

test("no way to reach them is said, and saved prospects are marked", () => {
  const p = contactPriority({ ...base, prospect_id: "x" });
  assert.equal(p.score, 40);
  assert.equal(p.added, true);
  assert.ok(p.reasons.some((r) => /No phone or email/.test(r.label)));
});
