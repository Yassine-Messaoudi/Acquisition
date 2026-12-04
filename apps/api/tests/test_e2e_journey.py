"""Section 9 main journey through the HTTP API, with the worker and a fake local transport."""
import os

from app import dispatch

FIXTURE = os.path.join(os.path.dirname(__file__), "..", "..", "..", "fixtures", "demo_import_fr_garages.csv")


def ok(r):
    assert r.status_code == 200, r.text
    return r.json()


def test_main_journey(client, transport):
    c = client
    # Setup: truthful (fictional) sender identity, verified fictional payment readiness
    setup = ok(c.get("/api/v1/setup"))
    ok(c.put("/api/v1/setup/sender", json={"version": setup["sender"]["version"], "legal_name": "Studio Test (fictional)",
                                           "trading_name": "Studio Test", "from_name": "Studio Test",
                                           "from_email": "hello@studio-test.example", "country": "TN"}))
    pr = setup["payment_readiness"]
    r = c.put("/api/v1/setup/payment-readiness", json={"version": pr["version"], "status": "verified"})
    assert r.status_code == 422  # verification needs the operator's confirmations
    ok(c.put("/api/v1/setup/payment-readiness", json={
        "version": pr["version"], "status": "verified", "accepted_activity": "TEST", "invoice_identity": "TEST",
        "receiving_method": "TEST", "payment_instructions": "TEST ONLY", "withdrawal_path": "TEST"}))
    src = ok(c.post("/api/v1/sources", json={"name": "Fictional CSV", "status": "approved", "perm_retention": "yes",
                                            "perm_prospecting": "yes", "explanation": "Fictional records"}))

    # 1. Import fictional records
    with open(FIXTURE, "rb") as fh:
        prev = ok(c.post("/api/v1/imports/preview", files={"file": ("garages.csv", fh, "text/csv")},
                         data={"source_policy_id": src["id"]}))
    assert prev["counts"]["new"] >= 3 and prev["status"] == "previewed"
    ok(c.post(f"/api/v1/imports/{prev['id']}/commit"))
    opps = ok(c.get("/api/v1/opportunities?q=Martin"))["items"]
    assert len(opps) == 1
    oid = opps[0]["id"]
    detail = ok(c.get(f"/api/v1/opportunities/{oid}"))
    contact = detail["contacts"][0]
    assert detail["turnover"] == []  # unknown revenue stays unknown

    # 2. Evidence and qualification
    ok(c.patch(f"/api/v1/locations/{detail['location']['id']}", json={"version": detail["location"]["version"],
                                                                       "website_status": "search_found_none"}))
    ev = ok(c.post(f"/api/v1/opportunities/{oid}/evidence", json={"claim_type": "no_independent_website",
                                                                 "value": "Search on 2026-12-03 found only a directory listing."}))
    ok(c.post(f"/api/v1/evidence/{ev['id']}/verify", json={"state": "verified"}))
    detail = ok(c.get(f"/api/v1/opportunities/{oid}"))
    ok(c.patch(f"/api/v1/opportunities/{oid}", json={"version": detail["opportunity"]["version"], "fit_assessment": {
        "business_service_fit": "yes", "language_fit": "yes", "realistic_scope": "yes"}, "research_state": "sufficient"}))
    q = ok(c.post(f"/api/v1/opportunities/{oid}/qualify"))
    assert q["total_points"] >= 40

    # 3. Permission basis, then a quote without any revenue input
    perm = ok(c.post(f"/api/v1/contacts/{contact['id']}/permissions", json={
        "basis": "relevant_b2b_rule", "professional_role": "Gérant",
        "relevance_explanation": "Website offer relevant to the manager", "source_notice_version": "notice-v1"}))
    assert perm["decision"] == "eligible", perm
    quote = ok(c.post(f"/api/v1/opportunities/{oid}/quotes", json={"items": [{"item_key": "pilot_site", "quantity": "1"}]}))
    assert quote["final_price"] == "975.00"

    # 4. Compose, preview, send to the local transport
    d = ok(c.post(f"/api/v1/opportunities/{oid}/drafts", json={
        "contact_id": contact["id"], "template_key": "no_independent_website", "language": "fr",
        "fields": {"observation": "Je n'ai trouvé qu'une fiche d'annuaire pour votre garage.", "observation_evidence_id": ev["id"],
                   "offer_scope": "un site de trois pages", "next_step": "Un appel de 15 minutes ?"}}))
    prevw = ok(c.get(f"/api/v1/drafts/{d['id']}/preview"))
    assert prevw["status"] == "Ready to send", prevw
    sent = ok(c.post(f"/api/v1/drafts/{d['id']}/send", json={}, headers={"Idempotency-Key": "send-1"}))
    while dispatch.run_once("e2e"):
        pass
    outbox = ok(c.get("/api/v1/outbox"))
    assert outbox[0]["state"] == "accepted_by_transport"

    # 5. Synthetic reply through the documented development path
    detail = ok(c.get(f"/api/v1/opportunities/{oid}"))
    thread_id = detail["threads"][0]["id"]
    rep = ok(c.post("/api/v1/dev/inbound", json={"from_email": contact["email"], "subject": "Re: site", "thread_id": thread_id,
                                                 "body": "Bonjour, intéressé. Envoyez-moi une proposition."}))
    assert rep["classification"] == "human_reply" and rep["match_method"] == "in_reply_to"
    ok(c.post(f"/api/v1/inbox/messages/{rep['id']}/classify", json={"classification": "interested"}))
    assert ok(c.get(f"/api/v1/opportunities/{oid}"))["opportunity"]["sales_stage"] == "replied"

    # 6. Proposal and acceptance with evidence
    prop = ok(c.post(f"/api/v1/opportunities/{oid}/proposals", json={"quote_id": quote["id"], "language": "fr"}))
    assert "975.00" in prop["rendered_html"]
    assert c.post(f"/api/v1/proposals/{prop['id']}/accept", json={"method": "written_reply", "evidence": "x"}).status_code == 409
    ok(c.post(f"/api/v1/proposals/{prop['id']}/mark_sent", json={}))
    acc = ok(c.post(f"/api/v1/proposals/{prop['id']}/accept", json={"method": "written_reply", "evidence": "Email of 4 Dec",
                                                                    "inbound_message_id": rep["id"]}))
    pid = acc["project_id"]

    # 7. Partial then completed deposit
    proj = ok(c.get(f"/api/v1/projects/{pid}"))
    dep = proj["invoices"][0]
    # Nothing collected yet: the whole contract is still to collect, draft deposit invoice included.
    assert proj["economics"]["outstanding_total"] == "975.00"
    assert proj["economics"]["draft_invoices"] == "487.50" and proj["economics"]["uninvoiced"] == "487.50"
    ok(c.post(f"/api/v1/invoices/{dep['id']}/issue", json={}))
    p1 = ok(c.post("/api/v1/payments", json={"project_id": pid, "gross_amount": "200.00", "fee_amount": "4.00", "reference": "TR1"}))
    ok(c.post(f"/api/v1/payments/{p1['id']}/verify", json={}))
    ok(c.post(f"/api/v1/payments/{p1['id']}/allocate", json={"invoice_id": dep["id"], "amount": "200.00"}))
    assert ok(c.get(f"/api/v1/projects/{pid}"))["status"] == "planned"
    p2 = ok(c.post("/api/v1/payments", json={"project_id": pid, "gross_amount": "287.50", "fee_amount": "4.00", "reference": "TR2"}))
    ok(c.post(f"/api/v1/payments/{p2['id']}/verify", json={}))
    ok(c.post(f"/api/v1/payments/{p2['id']}/allocate", json={"invoice_id": dep["id"], "amount": "287.50"}))
    assert ok(c.get(f"/api/v1/projects/{pid}"))["status"] == "ready"

    # 8. Content intake gates the start of work; images need a recorded use basis.
    r = c.post(f"/api/v1/projects/{pid}/transition", json={"to": "active"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "content_not_ready"
    for item in ok(c.get(f"/api/v1/projects/{pid}"))["content"]["items"]:
        patch = {"version": item["version"], "status": "accepted"}
        if item["kind"] in ("image", "logo"):
            r = c.patch(f"/api/v1/content/{item['id']}", json=patch)
            assert r.status_code == 422 and r.json()["error"]["code"] == "use_basis_required"
            patch["use_basis"] = "client_owned"
        ok(c.patch(f"/api/v1/content/{item['id']}", json=patch))
    assert ok(c.get(f"/api/v1/projects/{pid}"))["content"]["ready"] is True

    # 9. Delivery work and final balance
    ok(c.post(f"/api/v1/projects/{pid}/transition", json={"to": "active"}))
    ok(c.post("/api/v1/time-entries", json={"opportunity_id": oid, "category": "research", "minutes": 90}))
    ok(c.post("/api/v1/time-entries", json={"project_id": pid, "category": "implementation", "minutes": 1200}))
    ok(c.post("/api/v1/expenses", json={"project_id": pid, "amount": "12.00", "description": "Stock photo licence"}))
    ok(c.post(f"/api/v1/projects/{pid}/transition", json={"to": "client_review"}))
    bal = ok(c.post(f"/api/v1/projects/{pid}/balance-invoice"))
    ok(c.post(f"/api/v1/invoices/{bal['id']}/issue", json={}))
    p3 = ok(c.post("/api/v1/payments", json={"project_id": pid, "gross_amount": "487.50", "fee_amount": "4.00", "reference": "TR3"}))
    ok(c.post(f"/api/v1/payments/{p3['id']}/verify", json={}))
    ok(c.post(f"/api/v1/payments/{p3['id']}/allocate", json={"invoice_id": bal["id"], "amount": "487.50"}))
    ok(c.post(f"/api/v1/projects/{pid}/transition", json={"to": "completed"}))

    # 9. Economics
    proj = ok(c.get(f"/api/v1/projects/{pid}"))
    assert proj["economics"]["outstanding_total"] == "0.00"
    eur = proj["economics"]["currency_results"]["EUR"]
    assert eur["net_sale_collected"] == "975.00"
    assert eur["fees_withheld"] == "12.00" and eur["direct_expenses"] == "12.00"
    assert eur["contribution"] == "951.00"
    assert proj["economics"]["hours"] == "21.50"
    assert eur["effective_hourly_contribution"] == "44.23"
    funnel = ok(c.get("/api/v1/reports/funnel"))
    assert {s["label"]: s["count"] for s in funnel["steps"]}["Completed"] == 1
    overview = ok(c.get("/api/v1/overview"))
    assert overview["collected_by_currency"] == {"EUR": "975.00"}
