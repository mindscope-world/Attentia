from tests.test_platform import QUICK_CAMPAIGN


async def test_advertiser_owns_campaign_lifecycle(client, advertiser, admin, demo):
    r = await client.post("/campaigns", json=QUICK_CAMPAIGN, headers=advertiser)
    assert r.status_code == 201, r.text
    cid = r.json()["id"]
    assert r.json()["status"] == "draft"

    # another advertiser/admin view: the owner sees it, a participant does not
    assert any(c["id"] == cid for c in (await client.get("/campaigns", headers=advertiser)).json())
    assert (await client.get("/campaigns", headers=demo)).status_code == 403

    # edit budget and publish, then pause
    r = await client.patch(f"/campaigns/{cid}", json={"budget_total": "50"}, headers=advertiser)
    assert r.status_code == 200 and r.json()["budget_total"] == "50.00"
    assert (await client.post(f"/campaigns/{cid}/status", json={"status": "active"}, headers=advertiser)).status_code == 200
    assert any(i["id"] == cid for i in (await client.get("/campaigns/feed", headers=demo)).json()["items"])
    assert (await client.post(f"/campaigns/{cid}/status", json={"status": "paused"}, headers=advertiser)).status_code == 200
    assert not any(i["id"] == cid for i in (await client.get("/campaigns/feed", headers=demo)).json()["items"])

    # analytics are available to the owner
    r = await client.get(f"/analytics/campaigns/{cid}", headers=advertiser)
    assert r.status_code == 200 and r.json()["campaign_id"] == cid


async def test_advertiser_can_delete_only_unrun_drafts(client, advertiser, admin, demo):
    draft = (await client.post("/campaigns", json=QUICK_CAMPAIGN, headers=advertiser)).json()["id"]
    assert (await client.delete(f"/campaigns/{draft}", headers=advertiser)).status_code == 204
    assert (await client.get(f"/campaigns/{draft}", headers=advertiser)).status_code == 404

    live = (await client.post("/campaigns", json={**QUICK_CAMPAIGN, "name": "Live one"}, headers=advertiser)).json()["id"]
    await client.post(f"/campaigns/{live}/status", json={"status": "active"}, headers=advertiser)
    r = await client.delete(f"/campaigns/{live}", headers=advertiser)
    assert r.status_code == 409  # not a draft anymore


async def test_advertisers_cannot_touch_each_others_campaigns(client, advertiser, admin):
    cid = (await client.post("/campaigns", json=QUICK_CAMPAIGN, headers=admin)).json()["id"]  # owned by the admin
    assert (await client.patch(f"/campaigns/{cid}", json={"name": "hijack"}, headers=advertiser)).status_code == 404
    assert (await client.delete(f"/campaigns/{cid}", headers=advertiser)).status_code == 404
    assert (await client.get(f"/analytics/campaigns/{cid}", headers=advertiser)).status_code == 404


async def test_demo_flag_is_admin_only_but_defaults_to_real_for_advertisers(client, advertiser):
    r = await client.post("/campaigns", json=QUICK_CAMPAIGN, headers=advertiser)
    assert r.status_code == 201 and r.json()["is_demo"] is False
    r = await client.post("/campaigns", json={**QUICK_CAMPAIGN, "is_demo": True}, headers=advertiser)
    assert r.status_code == 403
