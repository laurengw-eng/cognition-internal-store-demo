/* Find substitute: the in-stock items a shopper can pick instead of an out-of-stock variant.
 *
 * Plain JavaScript with no DOM, so tests/test_substitutes.py can run it under Node. The product page loads it
 * before app.js, which lists its result in the popup.
 *
 * The same kind is the same category (owner's decision, 20 Dec 2026): a puffer vest matches a puffer jacket,
 * a tote bag matches a backpack, and a tote bag never matches a hoodie. Ranking, best first:
 *   0  the same product, another in-stock colour, in the same size
 *   1  another product in the same category, in the same size
 *   2  the same product, in another size
 *   3  another product in the same category, in another size
 * Ties go by product name, then SKU. The variant itself and anything out of stock are never listed.
 */
(function (root) {
  "use strict";

  var SUBSTITUTE_LIMIT = 6;

  function rankOf(sameProduct, sameSize) {
    if (sameSize) return sameProduct ? 0 : 1;
    return sameProduct ? 2 : 3;
  }

  // products: the catalogue's products (each with category, name, id and variants with sku, size and available).
  // Returns up to SUBSTITUTE_LIMIT picks, each { product, variant }.
  function substitutesFor(products, product, variant) {
    if (!product || !variant || !product.category) return [];
    var picks = [];
    (products || []).forEach(function (p) {
      if (p.category !== product.category) return;
      (p.variants || []).forEach(function (v) {
        if (v.sku === variant.sku || v.available <= 0) return;
        picks.push({ rank: rankOf(p.id === product.id, v.size === variant.size), product: p, variant: v });
      });
    });
    picks.sort(function (a, b) {
      return a.rank - b.rank || a.product.name.localeCompare(b.product.name) || a.variant.sku.localeCompare(b.variant.sku);
    });
    return picks.slice(0, SUBSTITUTE_LIMIT).map(function (x) {
      return { product: x.product, variant: x.variant };
    });
  }

  var api = { SUBSTITUTE_LIMIT: SUBSTITUTE_LIMIT, substitutesFor: substitutesFor };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  root.CogSubstitutes = api;
})(typeof window !== "undefined" ? window : globalThis);
