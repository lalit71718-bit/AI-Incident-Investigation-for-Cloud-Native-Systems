"""One website belongs to one company. Nothing leaves the computer (the fixture `net`)."""
from concurrent.futures import ThreadPoolExecutor

import psycopg
import pytest
from test_live_checks import mine, net, rounds  # noqa: F401
from test_tenancy import app, incident, join, person  # noqa: F401

from app import websites

URL = "https://shop.example.com/"


def add(c, url=URL, **k):
    return c.post("/api/monitoring/checks", json={"name": "Shop", "url": url}, **k)


def orgs(c):
    return [o["name"] for o in c.get("/api/auth/me").json()["orgs"]]


@pytest.mark.parametrize("url,same", [("http://shop.example.com/", True), ("https://www.shop.example.com/", True), ("https://SHOP.example.com:443/health", True), ("https://shop.example.com/a/b", True),
                                      ("https://api.shop.example.com/", False), ("https://shop.example.org/", False), ("https://myshop.example.com/", False)])
def test_what_counts_as_the_same_website(app, net, url, same):  # noqa: F811
    assert add(person(app, "ana", "Blue Bakery")).status_code == 201
    assert add(person(app, "ben", "Rival"), url).status_code == (409 if same else 201)


def test_www_alone_is_not_cut_off():
    assert websites.site("https://www.com/") == "www.com" and websites.site("https://www.a.com/") == "a.com"


def test_a_second_company_for_the_same_website_is_not_made_and_the_first_can_be_opened_again(app, net):  # noqa: F811
    boss = person(app, "ana")
    first = boss.post("/api/orgs", json={"name": "FraudScope", "website": URL}).json()["org"]["id"]
    assert boss.get("/api/setup").json()["website"] is True
    iid = incident(boss)
    r = boss.post("/api/orgs", json={"name": "FraudScope", "website": "http://www.shop.example.com/start"})
    d = r.json()
    assert (r.status_code, d["code"], d["site"]) == (409, "website_taken", "shop.example.com") and orgs(boss) == ["FraudScope"]
    c, = d["companies"]
    assert (c["id"], c["name"], c["incidents"], c["canManage"]) == (first, "FraudScope", 1, True)
    assert boss.post("/api/orgs", json={"name": "Without a website"}).status_code == 201
    assert add(boss).json()["companies"][0]["id"] == first  # the set-up page refuses it too
    assert boss.post("/api/orgs/switch", json={"orgId": first}).status_code == 200
    assert [i["id"] for i in mine(boss)] == [iid]  # the history is there


def test_a_stranger_learns_only_that_it_is_used(app, net):  # noqa: F811
    boss, other = person(app, "ana", "Blue Bakery"), person(app, "ben", "Rival")
    add(boss)
    for r in (add(other), other.post("/api/orgs", json={"name": "Third", "website": URL})):
        assert r.status_code == 409 and r.json()["companies"] == [] and "Blue" not in r.text and "ana" not in r.text and boss.org not in r.text
    assert orgs(other) == ["Rival"]


def test_a_member_who_may_not_change_settings_can_still_open_it(app, net):  # noqa: F811
    boss = person(app, "ana", "Blue Bakery")
    add(boss)
    c, = join(app, boss, "aud", "auditor").post("/api/orgs", json={"name": "Again", "website": URL}).json()["companies"]
    assert c["id"] == boss.org and c["canManage"] is False


def test_own_pages_and_removed_addresses(app, net):  # noqa: F811
    boss, other = person(app, "ana", "Blue Bakery"), person(app, "ben", "Rival")
    cid = add(boss).json()["id"]
    second = add(boss, URL + "health").json()["id"]
    assert add(boss).json()["code"] == "invalid"  # the same address twice in one company, as before
    boss.delete(f"/api/monitoring/checks/{cid}")
    assert add(other).status_code == 409
    boss.delete(f"/api/monitoring/checks/{second}")
    assert add(other).status_code == 201


def test_companies_that_shared_a_website_before_keep_it(app, net, test_db_url):  # noqa: F811
    boss = person(app, "ana", "FraudScope")
    old = boss.org
    add(boss)
    new = boss.post("/api/orgs", json={"name": "FraudScope 2"}).json()["org"]["id"]
    with psycopg.connect(test_db_url) as c:
        c.execute("INSERT INTO live_checks (id,org_id,name,url,created_by) SELECT gen_random_uuid(),%s,name,url,created_by FROM live_checks", (new,))
    incident(boss)  # in the newer one
    assert add(boss, URL + "health").status_code == 201
    d = boss.post("/api/orgs", json={"name": "FraudScope", "website": URL}).json()
    assert [(c["id"], c["incidents"]) for c in d["companies"]] == [(new, 1), (old, 0)]  # most history first
    net.site = 500
    rounds(3)
    assert len(mine(boss)) == 3


@pytest.mark.parametrize("bad", ["shop", 5, ["x"], {"a": 1}, "https://localhost/", "https://a.example/?k=1"])
def test_a_bad_address_makes_no_company(app, net, bad):  # noqa: F811
    boss = person(app, "ana")
    assert boss.post("/api/orgs", json={"name": "Shop", "website": bad}).status_code == 400 and orgs(boss) == []


def test_at_the_same_moment_only_one_company_gets_it(app, net):  # noqa: F811
    people = [person(app, n) for n in ("ana", "ben", "cat", "dan")]
    with ThreadPoolExecutor(4) as pool:
        codes = sorted(r.status_code for r in pool.map(lambda c: c.post("/api/orgs", json={"name": "Shop", "website": URL}), people))
    assert codes == [201, 409, 409, 409] and sum(len(orgs(c)) for c in people) == 1
