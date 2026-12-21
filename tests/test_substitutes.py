"""Find substitute (web/substitutes.js, the product page's out-of-stock button).

The rule runs in the browser, so these tests run the same file under Node with the catalogue the API serves. The
same kind is the same category (owner's decision, 20 Dec 2026). Ranking and the limit are in the file's header.
Skipped only where Node is not installed.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from tests.support import MEMBER, H

WEB = Path(__file__).resolve().parent.parent / "web"
SUBSTITUTES_JS = WEB / "substitutes.js"

DRIVER = """
const fs = require("fs");
const substitutes = require(process.argv[1]);
const input = JSON.parse(fs.readFileSync(0, "utf8"));
const picks = substitutes.substitutesFor(input.products, input.product, input.variant);
process.stdout.write(JSON.stringify(picks.map(p => ({ name: p.product.name, sku: p.variant.sku, available: p.variant.available }))));
"""


@pytest.fixture(scope="module", autouse=True)
def _need_node():
    if shutil.which("node") is None:
        pytest.skip("Node is not installed, so web/substitutes.js cannot be run")


def _catalogue(client) -> list[dict]:
    """The products the shop reads: the list, then each product's detail (with its variants and categories)."""
    listed = client.get("/api/products", headers=H(MEMBER)).json()
    return [client.get(f"/api/products/{p['id']}", headers=H(MEMBER)).json() for p in listed]


def _product(products: list[dict], name: str) -> dict:
    return next(p for p in products if p["name"] == name)


def _variant(products: list[dict], sku: str) -> dict:
    for p in products:
        for v in p["variants"]:
            if v["sku"] == sku:
                return v
    raise AssertionError(f"no variant {sku}")


def _substitutes(products: list[dict], sku: str) -> list[dict]:
    """The picks for a variant, as the product page would list them. Runs web/substitutes.js under Node."""
    variant = _variant(products, sku)
    owner = next(p for p in products if any(v["sku"] == sku for v in p["variants"]))
    payload = json.dumps({"products": products, "product": owner, "variant": variant})
    result = subprocess.run(
        ["node", "-e", DRIVER, str(SUBSTITUTES_JS)],
        input=payload,
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(result.stdout)


def _skus(picks: list[dict]) -> list[str]:
    return [p["sku"] for p in picks]


def test_every_product_has_a_category_on_the_api(client):
    products = _catalogue(client)
    assert all(p.get("category") for p in products), [p["name"] for p in products if not p.get("category")]
    assert _product(products, "Hoodie")["category"] == "tops"
    assert _product(products, "Crew neck")["category"] == "tops"
    assert _product(products, "Tote bag")["category"] == "bags"


def test_puffer_vest_out_of_stock_lists_the_puffer_jacket(client):
    products = _catalogue(client)
    assert _variant(products, "CG-PVEST-BLK-M")["available"] == 0, "the seeded vest medium is the out-of-stock size"
    picks = _substitutes(products, "CG-PVEST-BLK-M")
    assert "CG-PJKT-BLK-M" in _skus(picks), "the same size of the puffer jacket is the closest match"
    assert all(_variant(products, p["sku"])["available"] > 0 for p in picks), "nothing out of stock is listed"
    # The same product's other colour, in the same size, is listed before anything else.
    assert picks[0]["sku"] == "CG-PVEST-NVY-M"


def test_tote_bag_lists_a_backpack(client):
    products = _catalogue(client)
    # The rule takes the variant as given (the page only asks for out-of-stock ones), so the tote need not be out here.
    picks = _substitutes(products, "CG-TOTE-NAT")
    assert "CG-PACK-BLK" in _skus(picks)


def test_tote_bag_does_not_list_a_hoodie(client):
    products = _catalogue(client)
    picks = _substitutes(products, "CG-TOTE-NAT")
    names = {p["name"] for p in picks}
    assert "Hoodie" not in names and "Crew neck" not in names and "T-shirt" not in names
    assert names <= {"Tote bag", "Backpack"}, names


def test_crew_neck_and_hoodie_substitute_both_ways(client):
    products = _catalogue(client)
    # A hoodie's black XL is out of stock (seed): the crew neck in the same size is the suggested substitute.
    assert _variant(products, "CG-HOOD-BLK-XL")["available"] == 0
    assert "CG-CREW-BLK-XL" in _skus(_substitutes(products, "CG-HOOD-BLK-XL"))
    # And the other way: a crew neck in a size that is out gets the hoodies in the same size.
    to_hoodie = _skus(_substitutes(products, "CG-CREW-BLK-M"))
    assert "CG-HOOD-GRY-M" in to_hoodie and "CG-HOOD-BLK-M" in to_hoodie


def test_the_list_is_capped_at_six_and_leaves_out_the_variant_itself(client):
    products = _catalogue(client)
    picks = _substitutes(products, "CG-HOOD-BLK-XL")
    assert 0 < len(picks) <= 6
    assert "CG-HOOD-BLK-XL" not in _skus(picks)
    assert len(picks) == 6, "enough in-stock tops to fill the list, so the cap is what limits it"


def test_out_of_stock_hoodie_is_not_offered_as_a_substitute(client):
    products = _catalogue(client)
    assert _variant(products, "CG-HOOD-GRY-XL")["available"] == 0
    assert "CG-HOOD-GRY-XL" not in _skus(_substitutes(products, "CG-HOOD-BLK-XL"))


def test_the_product_page_loads_the_substitute_rule_before_the_page_script(client):
    html = client.get("/product.html").text
    assert html.index('src="substitutes.js"') < html.index('src="app.js"')
    response = client.get("/substitutes.js")
    assert response.status_code == 200
    assert "substitutesFor" in response.text
