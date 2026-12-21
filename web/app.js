/* Cognition internal merch store, clickable demo.
 *
 * Plain JavaScript, no build step. Every page calls the existing /api endpoints with the
 * X-User-Email header (the demo sign-in). The rules (stock, the office rule, the window, flags,
 * cancellation) are decided by the backend; this file only shows what the API returns, and
 * blocks obvious mistakes early (for example, a quantity above what is in stock).
 *
 * Interactive things that would connect to another system (Slack, the vendor, the headcount
 * sheet) open a popup that says what the connected version would do. Nothing is sent.
 */
(function () {
  "use strict";

  var EMAIL_KEY = "merch.email";
  var PENDING_KEY = "merch.pending";
  var CART_PREFIX = "merch.cart.";
  var CANCEL_MINUTES_FALLBACK = 5;

  var NAV = [
    { href: "index.html", label: "Home" },
    { href: "conference.html", label: "Conference" },
    { href: "recruiting.html", label: "Recruiting" },
    { href: "marketing.html", label: "Marketing" },
    { href: "general.html", label: "General" },
    { href: "gifting.html", label: "Customer gifting" },
    { href: "accessories.html", label: "Accessories" },
    { href: "orders.html", label: "Orders" },
    { href: "help.html", label: "Help" }
  ];

  var ICON_BIN =
    '<svg viewBox="0 0 24 24" fill="none" stroke="#000" stroke-width="1.6" stroke-linecap="round" aria-hidden="true">' +
    '<path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13"/></svg>';
  var ICON_HELP =
    '<svg viewBox="0 0 24 24" fill="none" stroke="#000" stroke-width="1.6" stroke-linejoin="round" aria-hidden="true">' +
    '<path d="M3 5.5h18v11H10l-5 4v-4H3z"/></svg>';

  var COLLECTION_TITLES = {
    conference: "Conference",
    recruiting: "Recruiting",
    marketing: "Marketing",
    general: "General",
    accessories: "Accessories"
  };

  var LOCATION_LABELS = { office: "Office", home: "Home", event: "Event or venue", other: "Other" };

  var COUNTRIES = [
    ["", "United States (default)"],
    ["US", "United States"],
    ["GB", "United Kingdom"],
    ["AU", "Australia"],
    ["KR", "South Korea"],
    ["NZ", "New Zealand"],
    ["CA", "Canada"],
    ["DE", "Germany"],
    ["FR", "France"],
    ["JP", "Japan"],
    ["IN", "India"],
    ["SG", "Singapore"]
  ];

  var STATUS_LABELS = {
    placed: "Placed",
    flagged: "Placed, checked by People team",
    shipped: "Shipped",
    cancelled: "Cancelled",
    rejected: "Not placed",
    draft_pending_approval: "Draft, pending approval"
  };

  var STOCK_LABELS = { in_stock: "In stock", low_stock: "Low stock", out_of_stock: "Out of stock" };

  var SIZES = ["XS", "S", "M", "L", "XL", "XXL"];

  var state = { me: null, catalogue: null, cartKnown: false };

  // ---- small helpers ------------------------------------------------------------------------

  function esc(value) {
    return String(value === null || value === undefined ? "" : value).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }

  function byId(id) { return document.getElementById(id); }

  function getEmail() { return localStorage.getItem(EMAIL_KEY) || ""; }
  function setEmail(email) { localStorage.setItem(EMAIL_KEY, email); }
  function clearEmail() { localStorage.removeItem(EMAIL_KEY); }

  function store(key, value) { sessionStorage.setItem("merch." + key, JSON.stringify(value)); }
  function load(key) {
    try { return JSON.parse(sessionStorage.getItem("merch." + key)); } catch (e) { return null; }
  }
  function forget(key) { sessionStorage.removeItem("merch." + key); }

  function pad(n) { return (n < 10 ? "0" : "") + n; }
  function isoDay(d) { return d.getFullYear() + "-" + pad(d.getMonth() + 1) + "-" + pad(d.getDate()); }
  function parseDay(iso) {
    var p = String(iso).split("-");
    return new Date(+p[0], +p[1] - 1, +p[2]);
  }
  function fmtDay(iso) {
    if (!iso) return "not set";
    return parseDay(iso).toLocaleDateString("en-US", { month: "long", day: "numeric", year: "numeric" });
  }
  function fmtMonth(d) { return d.toLocaleDateString("en-US", { month: "long", year: "numeric" }); }
  function toDate(ts) {
    if (!ts) return null;
    return new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(ts) ? ts : ts + "Z");
  }
  function fmtTime(ts) {
    var d = toDate(ts);
    return d ? d.toLocaleString("en-US", { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }) : "";
  }

  function api(path, options) {
    options = options || {};
    var headers = { Accept: "application/json" };
    var email = getEmail();
    if (email) headers["X-User-Email"] = email;
    var init = { method: options.method || "GET", headers: headers };
    if (options.body !== undefined) {
      headers["Content-Type"] = "application/json";
      init.body = JSON.stringify(options.body);
    }
    // A raw body (the sizes sheet as CSV text).
    if (options.raw !== undefined) {
      headers["Content-Type"] = "text/csv";
      init.body = options.raw;
    }
    return fetch("/api" + path, init)
      .then(function (res) {
        return res.text().then(function (text) {
          var data = null;
          try { data = text ? JSON.parse(text) : null; } catch (e) { data = { message: text }; }
          return { ok: res.ok, status: res.status, data: data };
        });
      })
      .catch(function () {
        return { ok: false, status: 0, data: { message: "The store is not reachable right now. Try again." } };
      });
  }

  function messageOf(result) {
    var d = result && result.data;
    if (!d) return "Something went wrong.";
    if (typeof d.message === "string") return d.message;
    if (typeof d.detail === "string") return d.detail;
    if (Array.isArray(d.detail) && d.detail.length) {
      return d.detail.map(function (x) { return x.msg; }).join(" ");
    }
    return "Something went wrong (" + result.status + ").";
  }

  function isPeople() { return !!state.me && state.me.role === "people_team"; }
  function isManager() { return !!state.me && state.me.role === "manager"; }
  function roleLabel(role) {
    return { member: "Member", manager: "Manager", people_team: "People team" }[role] || role;
  }

  function toast(message) {
    var old = document.querySelector(".toast");
    if (old) old.remove();
    var el = document.createElement("div");
    el.className = "toast";
    el.setAttribute("role", "status");
    el.textContent = message;
    document.body.appendChild(el);
    setTimeout(function () { el.remove(); }, 3800);
  }

  function popup(title, eyebrow, body, buttons) {
    var scrim = document.createElement("div");
    scrim.className = "popup-scrim";
    scrim.innerHTML =
      '<div class="popup" role="dialog" aria-modal="true" aria-label="' + esc(title) + '">' +
      '<p class="eyebrow">' + esc(eyebrow) + "</p>" +
      "<h2>" + esc(title) + "</h2>" + body +
      '<div class="btn-row" data-buttons></div></div>';
    document.body.appendChild(scrim);
    var row = scrim.querySelector("[data-buttons]");
    var close = function () { scrim.remove(); };
    (buttons || []).forEach(function (b) {
      var btn = document.createElement("button");
      btn.type = "button";
      btn.className = "btn" + (b.secondary ? " secondary" : "");
      btn.textContent = b.label;
      btn.addEventListener("click", function () {
        if (b.onClick) b.onClick(scrim, close);
        else close();
      });
      row.appendChild(btn);
    });
    if (!buttons || !buttons.length) {
      var ok = document.createElement("button");
      ok.type = "button";
      ok.className = "btn secondary";
      ok.textContent = "Close";
      ok.addEventListener("click", close);
      row.appendChild(ok);
    }
    scrim.addEventListener("click", function (e) { if (e.target === scrim) close(); });
    var first = scrim.querySelector("button");
    if (first) first.focus();
    return { el: scrim, close: close };
  }

  // Slack: prepares a message and never sends it.
  function slackPrepare(options) {
    var body =
      '<label class="field"><span class="label">To</span><input class="input" readonly value="' + esc(options.to) + '"></label>' +
      '<label class="field"><span class="label">Message, ready to edit</span>' +
      '<textarea id="slack-text">' + esc(options.text) + "</textarea></label>" +
      '<p class="note">Nothing is sent. In the connected version this opens a Slack direct message to ' +
      esc(options.to) + " with this text ready. It is sent only when the person confirms the recipient and the wording.</p>";
    popup(options.title, "Slack · prepared, not sent", body, [
      {
        label: "Copy message",
        onClick: function () {
          var text = byId("slack-text").value;
          if (navigator.clipboard) navigator.clipboard.writeText(text).catch(function () {});
          toast("Copied. Nothing was sent.");
        }
      },
      { label: "Close", secondary: true }
    ]);
  }

  // Connected-only actions: say what they would do, do nothing.
  function connectedOnly(title, text) {
    popup(title, "Demo · not connected", '<p class="note">' + esc(text) + " Nothing is sent or changed in this demo.</p>", []);
  }

  // ---- shell ---------------------------------------------------------------------------------

  function buildShell() {
    var app = byId("app");
    if (!app) return;
    var current = document.body.getAttribute("data-nav") || "";
    var links = NAV.map(function (n) {
      var active = n.href === current;
      return '<a href="' + n.href + '"' + (active ? ' class="active" aria-current="page"' : "") + ">" + esc(n.label) + "</a>";
    }).join("");
    // The v3 left menu on every page: the wordmark, and the featured item in the footer (filled in once the catalogue loads).
    var isHome = document.body.getAttribute("data-page") === "home";
    var brand = '<a class="brand" href="index.html"><img class="brand-logo" src="brand-symbol.svg" alt="" width="26" height="26">Cognition <span>Merch Store</span></a>';
    var featured = '<div class="featured" id="featured"></div>';
    app.insertAdjacentHTML(
      "afterbegin",
      '<aside class="sidebar" aria-label="Main navigation">' +
        brand +
        '<nav class="nav" id="nav">' + links + "</nav>" +
        '<div class="sidebar-foot">' + featured +
        '<div class="who" id="who"></div>' +
          '<a class="help-toggle" href="help.html">' + ICON_HELP + "Help chat</a>" +
          '<button type="button" class="help-split" id="help-toggle" aria-expanded="false">Open beside this page</button>' +
        "</div></aside>"
    );
    var main = byId("main");
    // Every page says what it is: a wireframe demo, not the company's website.
    document.body.insertAdjacentHTML("beforeend", '<p class="demo-note" role="note">This is not an actual Cognition website. This was a wireframe demo.</p>');
    main.insertAdjacentHTML(
      "beforebegin",
      '<aside class="help-panel" id="help-panel" aria-label="Help chat">' +
        '<div class="btn-row between"><span class="eyebrow"><img class="bot-avatar" src="assets/help-bot.png" alt="" width="36" height="36"> Help chat · phase one</span>' +
        '<button type="button" class="btn secondary small" id="help-close">Close</button></div>' +
        '<div class="help-thread" id="help-thread"></div>' +
        '<div class="btn-row" id="help-escalate-slot"></div>' +
        '<form class="help-form" id="help-form"><input class="input" id="help-input" maxlength="1000" placeholder="Ask about an order" aria-label="Message to help"><button class="btn small" type="submit">Send</button></form>' +
        "</aside>"
    );
    // Home shows its own Basket button in the page heading instead of the floating cart icon.
    if (!isHome) {
      app.insertAdjacentHTML(
        "beforeend",
        '<a class="orders-tab" href="order-history.html">My orders</a>' +
        '<a class="cart-link" href="cart.html"><span>Basket (<span id="cart-count">0</span>)</span></a>'
      );
    }
    var helpToggle = byId("help-toggle");
    if (helpToggle) helpToggle.addEventListener("click", toggleHelp);
    byId("help-close").addEventListener("click", function () { setHelp(false); });
    byId("help-form").addEventListener("submit", function (e) {
      e.preventDefault();
      var input = byId("help-input");
      var text = input.value.trim();
      if (!text) return;
      input.value = "";
      askHelp(text, false);
    });
    // The escalate button is drawn only when someone is struggling (see renderHelp).
  }

  function decorateShell() {
    var who = byId("who");
    if (who) {
      who.innerHTML =
        "Signed in as " + esc(state.me.name) + "<br>" + esc(roleLabel(state.me.role)) +
        ' · <button type="button" id="signout">Sign out</button>';
      byId("signout").addEventListener("click", function () {
        clearEmail();
        sessionStorage.clear();
        location.href = "signin.html";
      });
    }
    var nav = byId("nav");
    var current = document.body.getAttribute("data-nav") || "";
    if (state.me.role === "member") {
      // Employees see their own merch sizes; the link sits in the menu, since members have no Admin page.
      appendNav(nav, "my-sizes.html", "My sizes", current);
    }
    if (isPeople() || isManager()) {
      appendNav(nav, "admin.html", "Admin", current);
    }
  }

  function appendNav(nav, href, label, current) {
    var link = document.createElement("a");
    link.href = href;
    link.textContent = label;
    if (current === href) { link.className = "active"; link.setAttribute("aria-current", "page"); }
    nav.appendChild(link);
  }

  function setHelp(open) {
    var app = byId("app");
    if (!app) return;
    app.classList.toggle("with-help", open);
    var toggle = byId("help-toggle");
    if (toggle) toggle.setAttribute("aria-expanded", open ? "true" : "false");
    if (open) renderHelp();
  }
  function toggleHelp() { setHelp(!byId("app").classList.contains("with-help")); }

  // ---- cart ------------------------------------------------------------------------------------

  function cartKey() { return CART_PREFIX + getEmail(); }
  function cartId() { return Number(localStorage.getItem(cartKey())) || null; }
  function forgetCart() { localStorage.removeItem(cartKey()); }

  // Resolves to the signed-in person's cart, or null. A cart the server no longer knows is forgotten.
  function getCart() {
    var id = cartId();
    if (!id) return Promise.resolve(null);
    return api("/cart/" + id).then(function (r) {
      if (!r.ok) { forgetCart(); return null; }
      return r.data;
    });
  }

  function refreshCart() {
    return getCart().then(function (cart) {
      var count = byId("cart-count");
      if (count) count.textContent = cart ? cart.item_count : 0;
      return cart;
    });
  }

  function availableOf(sku) {
    var entry = state.catalogue && state.catalogue.bySku[sku];
    return entry ? Math.max(entry.variant.available, 0) : null;
  }

  // Adds lines to the one cart this person has (created on first add). Refuses more than is in stock.
  function addToCart(lines) {
    return loadCatalogue().then(function () {
      return getCart();
    }).then(function (cart) {
      var merged = {};
      if (cart) cart.lines.forEach(function (l) { merged[l.sku] = l.quantity; });
      for (var i = 0; i < lines.length; i++) {
        var sku = lines[i].sku;
        merged[sku] = (merged[sku] || 0) + lines[i].quantity;
        var avail = availableOf(sku);
        if (avail !== null && merged[sku] > avail) {
          return { ok: false, message: avail + " in stock" };
        }
      }
      var body = { lines: Object.keys(merged).map(function (sku) { return { sku: sku, quantity: merged[sku] }; }) };
      var request = cart
        ? api("/cart/" + cart.id, { method: "PATCH", body: body })
        : api("/cart", { method: "POST", body: body });
      return request.then(function (r) {
        if (!r.ok) return { ok: false, message: messageOf(r) };
        localStorage.setItem(cartKey(), String(r.data.id));
        refreshCart();
        return { ok: true, cart: r.data };
      });
    });
  }

  // ---- catalogue -------------------------------------------------------------------------------

  function loadCatalogue() {
    if (state.catalogue) return Promise.resolve(state.catalogue);
    return api("/products").then(function (list) {
      if (!list.ok) throw new Error(messageOf(list));
      return Promise.all(list.data.map(function (p) { return api("/products/" + p.id); })).then(function (details) {
        var cat = { products: [], byId: {}, bySlug: {}, bySku: {} };
        details.forEach(function (d) {
          if (!d.ok) return;
          var p = d.data;
          cat.products.push(p);
          cat.byId[p.id] = p;
          cat.bySlug[p.slug] = p;
          (p.variants || []).forEach(function (v) { cat.bySku[v.sku] = { product: p, variant: v }; });
        });
        state.catalogue = cat;
        return cat;
      });
    });
  }

  function stockText(p) {
    var total = p.available_total || 0;
    if (total <= 0) return "Out of stock";
    var low = (p.variants || []).some(function (v) { return v.status === "low_stock" && v.available > 0; });
    return low ? total + " left" : "In stock";
  }

  function lineName(line) {
    var parts = [];
    if (line.colour) parts.push(line.colour);
    if (line.size && line.size !== "One size") parts.push(line.size);
    else if (line.size) parts.push("One size");
    return { name: line.product, variant: parts.join(" · ") };
  }

  // ---- shared pieces ---------------------------------------------------------------------------

  function header(eyebrow, title, sub) {
    return (
      '<div class="stack tight">' +
      '<p class="eyebrow">' + esc(eyebrow) + "</p>" +
      "<h1>" + esc(title) + "</h1>" +
      (sub ? '<p class="serif">' + esc(sub) + "</p>" : "") +
      "</div>"
    );
  }

  function errorNotice(message) {
    return '<div class="notice warn" role="alert"><span class="eyebrow">Not done</span>' + esc(message) + "</div>";
  }

  function renderInto(main, html) { main.innerHTML = html; }

  // ---- pages -----------------------------------------------------------------------------------

  // Home follows the v3 layout (design "Cognition merch store: desktop design (v3, Cognition items)", artboard 1. Home).
  // The kits, the shop order and the "Match it" copy are v3's own. Kit buttons say what they would do; nothing is added.
  var HOME_KITS = [
    {
      name: "Conference kit",
      items: "Hoodie x 40, Crew neck x 60, Devin otter plush x 20, Drink bottle x 40",
      parts: [["Hoodie", 40], ["Crew neck", 60], ["Devin otter plush", 20], ["Drink bottle", 40]],
      last: "Last ordered Nov 2026"
    },
    {
      name: "Campus recruiting kit",
      items: "T-shirt x 120, Denim hat x 60",
      parts: [["T-shirt", 120], ["Denim hat", 60]],
      last: "Last ordered Oct 2026"
    },
    {
      name: "New starter kit",
      items: "T-shirt x 1, Hoodie x 1, Drink bottle x 1",
      parts: [["T-shirt", 1], ["Hoodie", 1], ["Drink bottle", 1]],
      last: "Last ordered Dec 2026"
    }
  ];
  var HOME_SHOP_ORDER = ["devin-otter-plush", "hoodie", "crew-neck", "t-shirt", "denim-hat", "drink-bottle"];
  var HOME_FEATURED = { slug: "devin-otter-plush", name: "Devin otter plush" };
  var HOME_MATCH = [
    { title: "Start a conference kit", text: "Hoodie, crew neck, otter and bottle in one order, for a team that goes to events." },
    { title: "Pair the denim hat with the hoodie", text: "The two most-requested pieces for campus days." },
    { title: "Gift the otter", text: "The Devin otter plush is the easiest customer gift to send with a note." }
  ];

  // The mono line under a product: its first variant's colour (or size), then its SKU without the size.
  function homeDescriptor(p) {
    var v = (p.variants || [])[0];
    if (!v) return "";
    var code = p.size_kind === "apparel" ? v.sku.replace(/-[^-]+$/, "") : v.sku;
    return (v.colour || v.size) + " · " + code;
  }

  function homeTileHtml(p) {
    return (
      '<a class="home-tile" href="product.html?id=' + p.id + '">' +
      '<div class="home-img"><span class="home-pill">' + esc(stockText(p)) + '</span><span class="home-img-name">' + esc(p.name) + "</span></div>" +
      "<b>" + esc(p.name) + "</b>" +
      '<span class="home-mono">' + esc(homeDescriptor(p)) + "</span></a>"
    );
  }

  // The featured item in the left menu, on every page.
  function fillFeatured(cat) {
    var el = byId("featured");
    if (!el || !cat) return;
    var item = cat.bySlug[HOME_FEATURED.slug];
    el.innerHTML =
      '<span class="home-mono">FEATURED</span>' +
      (item ? '<a href="product.html?id=' + item.id + '">' + esc(HOME_FEATURED.name) + "</a>" : esc(HOME_FEATURED.name));
  }

  function pageHome(main) {
    return loadCatalogue().then(function (cat) {
      var rank = function (p) { var i = HOME_SHOP_ORDER.indexOf(p.slug); return i < 0 ? HOME_SHOP_ORDER.length : i; };
      var shop = cat.products.slice().sort(function (a, b) { return rank(a) - rank(b); });
      var featured = cat.bySlug[HOME_FEATURED.slug];
      var kits = HOME_KITS.map(function (kit, i) {
        return (
          '<div class="home-card home-kit">' +
          '<b class="home-card-title">' + esc(kit.name) + "</b>" +
          '<span class="home-card-text">' + esc(kit.items) + "</span>" +
          '<span class="home-mono">' + esc(kit.last) + "</span>" +
          '<button type="button" class="home-order" data-kit="' + i + '">Order again</button></div>'
        );
      });
      var match = HOME_MATCH.map(function (m) {
        return '<div class="home-card"><b class="home-card-title">' + esc(m.title) + '</b><span class="home-card-text">' + esc(m.text) + "</span></div>";
      });
      renderInto(
        main,
        '<div class="home-head">' +
          '<div class="home-actions"><a class="orders-tab" href="order-history.html">My orders</a>' +
          '<a class="home-basket" href="cart.html">Basket (<span id="cart-count">0</span>)</a></div></div>' +
          '<section class="home-section"><span class="home-mono home-label">ORDER AGAIN</span><div class="home-row">' + kits.join("") + "</div></section>" +
          '<section class="home-section"><span class="home-mono home-label">SHOP COGNITION MERCH</span><div class="home-scroll">' + shop.map(homeTileHtml).join("") + "</div></section>" +
          '<section class="home-section home-match"><span class="home-mono home-label">MATCH IT, FOR FUN</span><div class="home-row">' + match.join("") + "</div></section>"
      );
      refreshCart();
      main.querySelectorAll("[data-kit]").forEach(function (button) {
        button.addEventListener("click", function () {
          orderAgain(HOME_KITS[Number(button.getAttribute("data-kit"))]);
        });
      });
    });
  }

  // Order again: each kit item becomes a basket line, sized as the product page sizes a quantity (one unit goes to
  // a medium, or the first size in stock). Lines above what is in stock are left out, so the basket shows what fits.
  // Then the basket opens; the one basket per person is the same one the product pages add to.
  function kitLines(cat, parts) {
    var lines = {};
    parts.forEach(function (part) {
      var product = cat.products.filter(function (p) { return p.name === part[0]; })[0];
      var qty = part[1];
      if (!product) return;
      var open = product.variants.filter(function (v) { return v.available > 0; });
      if (!open.length) return;
      var pick = {};
      if (product.size_kind === "apparel") {
        var colour = open[0].colour || "";
        var inColour = open.filter(function (v) { return (v.colour || "") === colour; });
        if (qty === 1) {
          var medium = inColour.filter(function (v) { return v.size === "M"; })[0];
          pick[(medium || inColour[0]).sku] = 1;
        } else {
          pick = spreadQuantity(qty, inColour);
        }
      } else {
        pick[open[0].sku] = Math.min(qty, open[0].available);
      }
      Object.keys(pick).forEach(function (sku) {
        if (pick[sku] > 0) lines[sku] = (lines[sku] || 0) + pick[sku];
      });
    });
    return Object.keys(lines).map(function (sku) { return { sku: sku, quantity: lines[sku] }; });
  }

  function orderAgain(kit) {
    return loadCatalogue().then(function (cat) {
      var lines = kitLines(cat, kit.parts);
      if (!lines.length) return toast("None of the " + kit.name.toLowerCase() + " items is in stock right now.");
      return addToCart(lines).then(function (r) {
        if (!r.ok) return toast(r.message);
        location.href = "cart.html";
      });
    });
  }

  function pageCollection(main) {
    var key = document.body.getAttribute("data-collection");
    return loadCatalogue().then(function (cat) {
      var items = cat.products.filter(function (p) { return (p.collections || []).indexOf(key) >= 0; });
      renderInto(
        main,
        header(COLLECTION_TITLES[key].toUpperCase(), COLLECTION_TITLES[key], document.body.getAttribute("data-sub")) +
          (items.length ? '<div class="grid-tiles' + (items.length === 2 ? " two" : items.length === 3 ? " three" : "") + '">' + items.map(homeTileHtml).join("") + "</div>"
            : '<p class="empty">Nothing in this collection yet.</p>')
      );
    });
  }

  // Size pre-fill. Our assumption, not measured data: a histogram of the sizes in a population of mostly
  // engineers, who skew smaller. M and L carry most of an order, S and XL a few, XS and XXL the fewest.
  var SIZE_HISTOGRAM = { XS: 0.05, S: 0.15, M: 0.30, L: 0.27, XL: 0.18, XXL: 0.05 };

  // Spreads a quantity over the sizes in stock, by the histogram. Largest remainder, so the parts add up to the total.
  function spreadQuantity(total, variants) {
    var open = variants.filter(function (v) { return v.available > 0 && SIZE_HISTOGRAM[v.size] !== undefined; });
    var weight = open.reduce(function (s, v) { return s + SIZE_HISTOGRAM[v.size]; }, 0);
    var out = {};
    if (!open.length || total < 2) return out;
    var parts = open.map(function (v) {
      var exact = total * SIZE_HISTOGRAM[v.size] / weight;
      return { v: v, n: Math.floor(exact), rest: exact - Math.floor(exact) };
    });
    var left = total - parts.reduce(function (s, p) { return s + p.n; }, 0);
    parts.slice().sort(function (a, b) { return b.rest - a.rest; }).slice(0, left).forEach(function (p) { p.n += 1; });
    parts.forEach(function (p) { out[p.v.sku] = Math.min(p.n, Math.max(p.v.available, 0)); });
    return out;
  }

  function pageProduct(main) {
    var params = new URLSearchParams(location.search);
    return loadCatalogue().then(function (cat) {
      var p = params.get("id") ? cat.byId[params.get("id")] : cat.bySlug["hoodie"];
      if (!p) return renderInto(main, errorNotice("That product is not in the shop."));
      var colours = [];
      p.variants.forEach(function (v) { if (colours.indexOf(v.colour || "") < 0) colours.push(v.colour || ""); });
      var firstInStock = colours.filter(function (c) {
        return p.variants.some(function (v) { return (v.colour || "") === c && v.available > 0; });
      })[0];
      var colour = firstInStock !== undefined ? firstInStock : colours[0];
      var qtys = {};
      var shortNote = "";

      // The stock line's "Find substitute" button. Delegated, because the size table is redrawn on every change.
      main.addEventListener("click", function (e) {
        var button = e.target.closest ? e.target.closest("[data-find]") : null;
        if (!button) return;
        var entry = cat.bySku[button.getAttribute("data-find")];
        if (entry) showSubstitutes(cat, p, entry.variant);
      });

      function rowStatus(v, q) {
        if (v.available <= 0) {
          return '<span class="stock-out">Out of stock</span> ' +
            '<button type="button" class="btn secondary small" data-find="' + esc(v.sku) + '">Find substitute</button>';
        }
        if (q > v.available) return '<span class="stock-msg">' + v.available + " in stock</span>";
        return '<span class="mono">' + v.available + " in stock</span>";
      }

      // Repaints the parts that depend on quantities, without replacing the inputs (so typing keeps focus).
      function paint() {
        var variants = p.variants.filter(function (v) { return (v.colour || "") === colour; });
        var total = 0;
        var anyOver = false;
        variants.forEach(function (v) {
          var q = qtys[v.sku] || 0;
          total += q;
          if (q > Math.max(v.available, 0)) anyOver = true;
          var cell = byId("row-" + v.sku);
          if (cell) cell.innerHTML = rowStatus(v, q);
        });
        var button = byId("add-basket");
        if (button) {
          button.textContent = "Add " + total + " to basket";
          button.disabled = anyOver || total === 0;
        }
        var totalLine = byId("basket-total");
        if (totalLine) totalLine.textContent = "Total: " + total + " item" + (total === 1 ? "" : "s");
        var warn = byId("basket-warn");
        if (warn) {
          warn.textContent = anyOver ? "Some sizes are above what is in stock. Lower the quantity to add them." : shortNote;
          warn.classList.toggle("hidden", !anyOver && !shortNote);
        }
      }

      function draw() {
        var variants = p.variants.filter(function (v) { return (v.colour || "") === colour; });
        var rows = variants.map(function (v) {
          var q = qtys[v.sku] || 0;
          var out = v.available <= 0;
          return (
            "<tr><td>" + esc(v.size || "One size") + '</td><td class="qty"><input type="number" min="0" step="1" placeholder="0" data-sku="' + esc(v.sku) + '" value="' + (out || !q ? "" : q) + '"' +
            (out ? " disabled" : "") + ' aria-label="Quantity of ' + esc((v.colour || "") + " " + (v.size || "")) + '"></td><td id="row-' + esc(v.sku) + '">' + rowStatus(v, q) + "</td></tr>"
          );
        }).join("");
        var colourPills = colours.map(function (c) {
          return '<button type="button" class="pill" data-colour="' + esc(c) + '" aria-pressed="' + (c === colour) + '">' + esc(c || "Standard") + "</button>";
        }).join("");
        var sku = variants[0] ? variants[0].sku.replace(/-[^-]+$/, "") : "";
        renderInto(
          main,
          '<div class="pdp">' +
            '<div class="home-img pdp-img" aria-hidden="true"><span class="home-img-name">' + esc(p.name) + "</span></div>" +
            '<div class="pdp-info">' +
            '<div class="stack tight"><p class="eyebrow">' + esc(sku) + "</p><h1>" + esc(p.name) + "</h1>" +
            (p.description ? '<p class="serif">' + esc(p.description) + "</p>" : "") + "</div>" +
            (colours.length > 1 || colours[0] ? '<p class="label">Colour</p><div class="swatches">' + colourPills + "</div>" : "") +
            '<div class="field qty-any"><label class="label" for="total-qty">Quantity, any size</label>' +
            '<input class="input" id="total-qty" type="number" min="0" step="1" placeholder="0" value="' +
            (variants.reduce(function (s, v) { return s + (qtys[v.sku] || 0); }, 0) || "") + '">' +
            '<span class="hint">Two or more fill the sizes in for you. Change any size to set it yourself.</span></div>' +
            '<p class="label">Size breakdown · choose quantities</p>' +
            '<table class="size-table"><tbody>' + rows + "</tbody></table>" +
            '<p class="small" id="basket-total"></p>' +
            '<p class="stock-msg hidden" id="basket-warn">Some sizes are above what is in stock. Lower the quantity to add them.</p>' +
            '<div class="btn-row"><button type="button" class="btn" id="add-basket" disabled>Add 0 to basket</button></div>' +
            '<p class="pdp-note">You can order anything in stock. Quantities above what the warehouse holds cannot be ordered, and larger orders are flagged for People team review.</p>' +
            "</div></div>"
        );
        main.querySelectorAll("[data-colour]").forEach(function (b) {
          b.addEventListener("click", function () {
            colour = b.getAttribute("data-colour");
            draw();
          });
        });
        var sizeInputs = main.querySelectorAll("input[data-sku]");
        // "Find substitute" sits in the stock line; the table is redrawn on each change, so the listener is on the page.
        var totalField = byId("total-qty");
        var oneSize = variants.length === 1 && variants[0].size === "One size";
        function sumSizes() { return variants.reduce(function (s, v) { return s + (qtys[v.sku] || 0); }, 0); }
        function showSizes() {
          sizeInputs.forEach(function (input) {
            if (!input.disabled) input.value = qtys[input.getAttribute("data-sku")] || "";
          });
        }
        sizeInputs.forEach(function (input) {
          input.addEventListener("input", function () {
            var q = parseInt(input.value, 10);
            qtys[input.getAttribute("data-sku")] = isNaN(q) || q < 0 ? 0 : q;
            shortNote = "";
            totalField.value = sumSizes() || "";
            paint();
          });
        });
        // A quantity of two or more spreads over the sizes in stock by the histogram; one is left for the sizes to set.
        totalField.addEventListener("input", function () {
          var n = parseInt(totalField.value, 10);
          n = isNaN(n) || n < 0 ? 0 : n;
          variants.forEach(function (v) { qtys[v.sku] = 0; });
          if (oneSize) {
            if (n > 0) qtys[variants[0].sku] = Math.min(n, Math.max(variants[0].available, 0));
          } else if (n >= 2) {
            var filled = spreadQuantity(n, variants);
            Object.keys(filled).forEach(function (sku) { qtys[sku] = filled[sku]; });
          }
          var got = sumSizes();
          shortNote = !oneSize && n >= 2 && got < n ? "Only " + got + " of " + n + " fit the sizes in stock." : "";
          showSizes();
          paint();
        });
        byId("add-basket").addEventListener("click", function () {
          var lines = Object.keys(qtys).filter(function (s) { return qtys[s] > 0; }).map(function (s) {
            return { sku: s, quantity: qtys[s] };
          });
          addToCart(lines).then(function (r) {
            if (!r.ok) return toast(r.message);
            qtys = {};
            toast("Added to your cart.");
            draw();
          });
        });
        paint();
      }
      draw();
    });
  }

  // "Hoodie, Black, XL": a product's name with its colour and size, as the shop writes a variant.
  function variantLabel(product, variant) {
    var parts = [product.name];
    if (variant.colour) parts.push(variant.colour);
    if (variant.size && variant.size !== "One size") parts.push(variant.size);
    return parts.join(", ");
  }

  // Find substitute: in-stock items of the same category, as a short list (web/substitutes.js sets the order and the
  // limit). Demo: the shopper picks; nothing is added to the basket and nothing is substituted for them.
  function showSubstitutes(cat, product, variant) {
    var picks = window.CogSubstitutes.substitutesFor(cat.products, product, variant);
    var list = picks.map(function (x) {
      return '<li><a href="product.html?id=' + x.product.id + '">' + esc(variantLabel(x.product, x.variant)) + "</a>" +
        '<span class="mono">' + x.variant.available + " in stock</span></li>";
    }).join("");
    popup(
      "Substitutes for " + variantLabel(product, variant),
      "Demo · in stock now",
      (list
        ? '<ul class="sub-list">' + list + "</ul>"
        : '<p class="serif">Nothing else of this kind is in stock right now.</p>') +
        '<p class="note">Demo: substitute suggestions are a phase two feature.</p>',
      []
    );
  }

  // Step 1: cart
  function pageCart(main) {
    return getCart().then(function (cart) {
      if (!cart || !cart.lines.length) {
        return renderInto(
          main,
          header("Step 1 of 5 · Confirm your cart", "Your cart") +
            '<p class="empty">Your cart is empty.</p><a class="btn" href="index.html">Go to the shop</a>'
        );
      }
      var lines = cart.lines.map(function (l) {
        var n = lineName(l);
        return (
          '<div class="line-card"><div class="thumb" aria-hidden="true"></div>' +
          '<div class="info"><span class="name">' + esc(n.name) + '</span><span class="variant">' + esc(n.variant) + "</span>" +
          '<span class="mono">' + esc(l.sku) + "</span>" +
          (l.warning ? '<span class="stock-msg">' + esc(l.warning) + ". Lower the quantity to continue.</span>" : "") + "</div>" +
          '<div class="field qty"><label class="label" for="q-' + esc(l.sku) + '">Qty</label>' +
          '<input id="q-' + esc(l.sku) + '" type="number" min="0" step="1" value="' + l.quantity + '" data-qty="' + esc(l.sku) + '"></div>' +
          '<button type="button" class="trash" data-remove="' + esc(l.sku) + '" aria-label="Remove from cart">' + ICON_BIN + "</button></div>"
        );
      }).join("");
      renderInto(
        main,
        '<div class="stack">' +
          header("Step 1 of 5 · Confirm your cart", "Your cart") +
          // Phase one reminder (DECISIONS.md, cart reminder): Slack nudges before 5:00 PM local time. The demo sends nothing.
          '<div class="notice demo-banner" role="note"><span class="eyebrow">Demo: reminder sent by Slack in the live version</span>' +
          "Before 5:00 PM local time, Slack reminds you of a cart that is not checked out. Not sent in this demo.</div>" +
          '<div class="steps">' + lines + "</div>" +
          '<div class="btn-row"><a class="btn" href="details.html"' + (cart.can_place ? "" : ' aria-disabled="true" style="pointer-events:none;opacity:.4"') + ">Continue</a></div></div>"
      );
      function replaceLines(next, message) {
        api("/cart/" + cart.id, { method: "PATCH", body: { lines: next } }).then(function (r) {
          if (!r.ok) return toast(messageOf(r));
          if (message) toast(message);
          pageCart(main);
          refreshCart();
        });
      }
      main.querySelectorAll("[data-remove]").forEach(function (b) {
        b.addEventListener("click", function () {
          var sku = b.getAttribute("data-remove");
          var next = cart.lines.filter(function (l) { return l.sku !== sku; }).map(function (l) { return { sku: l.sku, quantity: l.quantity }; });
          replaceLines(next, "Removed from your cart.");
        });
      });
      main.querySelectorAll("[data-qty]").forEach(function (input) {
        input.addEventListener("change", function () {
          var sku = input.getAttribute("data-qty");
          var q = parseInt(input.value, 10);
          if (isNaN(q) || q < 0) q = 0;
          var next = cart.lines.map(function (l) { return { sku: l.sku, quantity: l.sku === sku ? q : l.quantity }; });
          replaceLines(next);
        });
      });
    });
  }

  // Step 2: your details (pre-filled from the signed-in person)
  function pageDetails(main) {
    var defaults = state.me.sender_defaults || {};
    var saved = load("sender") || defaults;
    renderInto(
      main,
      '<div class="stack">' +
        header("Step 2 of 5 · Your details", "Sender details", "Pre-filled from your profile. Check they are right.") +
        '<form class="form" id="details-form" novalidate>' +
        field("sender-name", "Name", saved.name, "text") +
        field("sender-email", "Email", saved.email, "email") +
        field("sender-team", "Team", saved.team, "text") +
        field("sender-office", "Office", saved.office, "text") +
        '<p class="small muted" id="details-error" role="alert"></p>' +
        '<div class="btn-row"><a class="btn secondary" href="cart.html">Back</a><button class="btn" type="submit">Continue</button></div>' +
        "</form></div>"
    );
    byId("details-form").addEventListener("submit", function (e) {
      e.preventDefault();
      var sender = {
        name: byId("sender-name").value.trim(),
        email: byId("sender-email").value.trim(),
        team: byId("sender-team").value.trim() || null,
        office: byId("sender-office").value.trim() || null
      };
      if (!sender.name || sender.email.indexOf("@") < 0) {
        byId("details-error").textContent = "Enter a name and an email address with @.";
        return;
      }
      store("sender", sender);
      location.href = "recipient.html";
    });
  }

  function field(id, label, value, type, extra) {
    return (
      '<div class="field"><label class="label" for="' + id + '">' + esc(label) + "</label>" +
      '<input id="' + id + '" type="' + (type || "text") + '" value="' + esc(value || "") + '"' + (extra || "") + "></div>"
    );
  }

  // The newest order that was placed (rejected orders have no placed date). Orders without one are left out.
  function lastPlacedOrder(orders) {
    var placed = orders.filter(function (o) { return !!o.placed_at; });
    placed.sort(function (a, b) { return toDate(b.placed_at) - toDate(a.placed_at); });
    return placed[0] || null;
  }

  // Step 3: recipient (all fields required; office warning for everyone but the People team).
  // With no recipient entered yet, the fields are pre-filled from the person's most recent order: its recipient's
  // name, address, city, location type and contact. Its country is not on the orders API, so it is not pre-filled.
  // Nothing else from that order is used. No past order: the fields stay empty.
  function pageRecipient(main) {
    var saved = load("recipient");
    return api("/orders").then(function (r) {
      var prefill = !saved && r.ok ? lastPlacedOrder(r.data) : null;
      drawRecipient(main, saved || (prefill ? prefill.recipient : null) || {}, prefill);
    });
  }

  // `saved` is what the fields show. `prefill` is the order they came from, and only then the note and Clear show.
  function drawRecipient(main, saved, prefill) {
    var typeOptions = '<option value=""' + (saved.location_type ? "" : " selected") + ">Choose one</option>" + Object.keys(LOCATION_LABELS).map(function (k) {
      return '<option value="' + k + '"' + (saved.location_type === k ? " selected" : "") + ">" + esc(LOCATION_LABELS[k]) + "</option>";
    }).join("");
    var countryOptions = COUNTRIES.map(function (c) {
      return '<option value="' + c[0] + '"' + ((saved.country || "") === c[0] ? " selected" : "") + ">" + esc(c[1]) + "</option>";
    }).join("");
    renderInto(
      main,
      '<div class="stack">' +
        header("Step 3 of 5 · Recipient", "Recipient", "All fields are required.") +
        (prefill
          ? '<p class="small mb10" id="prefill-note">Pre-filled from your last order on ' + esc(historyPlaced(prefill)) +
            ". Check they are right. " +
            '<button type="button" class="btn secondary small" id="prefill-clear">Clear</button></p>'
          : "") +
        '<form class="form" id="recipient-form" novalidate>' +
        field("r-name", "Recipient name *", saved.name, "text", ' placeholder="Enter name"') +
        field("r-address", "Delivery address *", saved.address, "text", ' placeholder="Street address"') +
        '<div class="form-2">' + field("r-city", "City *", saved.city, "text", ' placeholder="City"') +
        '<div class="field"><label class="label" for="r-type">Location type *</label><select id="r-type">' + typeOptions + "</select></div></div>" +
        field("r-contact", "Contact, phone or email *", saved.contact, "text", ' placeholder="Contact details"') +
        '<div class="field"><label class="label" for="r-country">Country</label><select id="r-country">' + countryOptions + "</select>" +
        '<span class="hint">Public holidays of this country count for the delivery window.</span></div>' +
        '<div id="office-warning" class="hidden"></div>' +
        '<div class="form-2">' +
        '<div class="field"><label class="label" for="r-headcount">Headcount (optional)</label><input id="r-headcount" type="number" min="1" value="' + esc(saved.headcount || "") + '"></div>' +
        '<div class="field"><label class="label" for="r-purpose">What is this for (optional)</label><input id="r-purpose" type="text" maxlength="300" value="' + esc(saved.purpose || "") + '"></div></div>' +
        '<p class="small muted" id="recipient-error" role="alert"></p>' +
        '<div class="btn-row"><a class="btn secondary" href="details.html">Back</a><button class="btn" type="submit">Continue</button></div>' +
        "</form></div>"
    );

    function officeWarning() {
      var box = byId("office-warning");
      var isOffice = byId("r-type").value === "office";
      if (!isOffice || isPeople()) {
        box.className = "hidden";
        box.innerHTML = "";
        return;
      }
      box.className = "";
      box.innerHTML =
        '<div class="notice warn" role="status"><span class="eyebrow">Office address</span>' +
        "Only the People team can send merch to an office. You can still fill this in: the People team will take it from here. " +
        "What is this for, who is it for, and which event or team needs it?</div>";
    }
    byId("r-type").addEventListener("change", officeWarning);
    officeWarning();

    // Clear empties the fields that were pre-filled. Headcount and purpose are not pre-filled, so they are left as they are.
    if (byId("prefill-clear")) {
      byId("prefill-clear").addEventListener("click", function () {
        ["r-name", "r-address", "r-city", "r-contact"].forEach(function (id) { byId(id).value = ""; });
        byId("r-type").value = "";
        byId("r-country").value = "";
        byId("prefill-note").remove();
        officeWarning();
      });
    }

    byId("recipient-form").addEventListener("submit", function (e) {
      e.preventDefault();
      var recipient = {
        name: byId("r-name").value.trim(),
        address: byId("r-address").value.trim(),
        city: byId("r-city").value.trim(),
        location_type: byId("r-type").value,
        contact: byId("r-contact").value.trim(),
        country: byId("r-country").value || null,
        headcount: byId("r-headcount").value ? parseInt(byId("r-headcount").value, 10) : null,
        purpose: byId("r-purpose").value.trim() || null
      };
      if (!recipient.name || recipient.address.length < 3 || !recipient.city || !recipient.location_type || recipient.contact.length < 3) {
        byId("recipient-error").textContent = "Fill in every field marked with *.";
        return;
      }
      store("recipient", recipient);
      location.href = "date.html";
    });
  }

  // Step 4: date you need it by (calendar, delivery window from the API)
  function pageDate(main) {
    return getCart().then(function (cart) {
      var recipient = load("recipient");
      if (!cart || !cart.lines.length) return renderInto(main, header("Step 4 of 5 · Date", "Date you need it by") + '<p class="empty">Your cart is empty.</p><a class="btn" href="cart.html">Back to cart</a>');
      if (!recipient) return renderInto(main, header("Step 4 of 5 · Date", "Date you need it by") + '<p class="empty">Add the recipient first.</p><a class="btn" href="recipient.html">Recipient</a>');
      var q = recipient.country ? "?country=" + encodeURIComponent(recipient.country) : "";
      return api("/cart/" + cart.id + "/window" + q).then(function (r) {
        if (!r.ok) return renderInto(main, errorNotice(messageOf(r)));
        var win = r.data;
        var chosen = load("date");
        var month = parseDay(chosen || win.earliest_date_needed);
        month = new Date(month.getFullYear(), month.getMonth(), 1);
        var earliestMonth = parseDay(win.earliest_date_needed);
        earliestMonth = new Date(earliestMonth.getFullYear(), earliestMonth.getMonth(), 1);

        function draw() {
          var first = new Date(month.getFullYear(), month.getMonth(), 1);
          var days = new Date(month.getFullYear(), month.getMonth() + 1, 0).getDate();
          var cells = ["S", "M", "T", "W", "T", "F", "S"].map(function (d) { return '<span class="dow">' + d + "</span>"; });
          for (var b = 0; b < first.getDay(); b++) cells.push('<span class="blank"></span>');
          for (var day = 1; day <= days; day++) {
            var iso = isoDay(new Date(month.getFullYear(), month.getMonth(), day));
            var tooSoon = iso < win.earliest_date_needed;
            cells.push(
              '<button type="button" data-day="' + iso + '"' + (tooSoon ? " disabled" : "") +
              ' aria-pressed="' + (iso === chosen) + '" aria-label="' + esc(fmtDay(iso)) + '">' + day + "</button>"
            );
          }
          var atStart = month <= earliestMonth;
          renderInto(
            main,
            '<div class="stack">' +
              header("Step 4 of 5 · Date you need it by", "When do you need it by?") +
              '<div class="calendar-wrap">' +
              '<div class="calendar"><div class="cal-head"><button type="button" id="cal-prev" aria-label="Previous month"' + (atStart ? " disabled" : "") + ">‹</button>" +
              '<span>' + esc(fmtMonth(month)) + '</span><button type="button" id="cal-next" aria-label="Next month">›</button></div>' +
              '<div class="cal-grid">' + cells.join("") + "</div></div>" +
              '<div class="summary"><span class="label">Needed by</span>' +
              '<span class="date">' + (chosen ? esc(fmtDay(chosen)) : "Pick a date") + "</span>" +
              '<p class="serif">Hey, we will figure out when you should send this. Do not worry about it.</p></div></div>' +
              windowTable(win) +
              '<div class="btn-row"><a class="btn secondary" href="recipient.html">Back</a>' +
              '<button class="btn" type="button" id="place-order"' + (chosen ? "" : " disabled") + ">Place order</button></div>" +
              '<div id="order-error"></div></div>'
          );
          byId("cal-prev") && byId("cal-prev").addEventListener("click", function () { month = new Date(month.getFullYear(), month.getMonth() - 1, 1); draw(); });
          byId("cal-next").addEventListener("click", function () { month = new Date(month.getFullYear(), month.getMonth() + 1, 1); draw(); });
          main.querySelectorAll("[data-day]").forEach(function (b) {
            b.addEventListener("click", function () {
              chosen = b.getAttribute("data-day");
              store("date", chosen);
              draw();
            });
          });
          byId("place-order").addEventListener("click", function () { placeOrder(cart, recipient, chosen); });
        }
        draw();
      });
    });
  }

  function windowTable(win) {
    return (
      '<div class="breakdown"><p class="eyebrow mb10">Delivery window · business days</p>' +
      '<table class="table"><tbody>' +
      "<tr><td>Processing</td><td class=\"num\">" + win.processing_days + "</td></tr>" +
      "<tr><td>Restock</td><td class=\"num\">" + win.restock_days + "</td></tr>" +
      "<tr><td>Transit</td><td class=\"num\">" + win.transit_days + "</td></tr>" +
      "<tr><td>Buffer</td><td class=\"num\">" + win.buffer_days + "</td></tr>" +
      '<tr class="total"><td>Total</td><td class="num">' + win.total_business_days + " business days</td></tr>" +
      "</tbody></table>" +
      '<p class="mono mt8">Weekends and public holidays in the United States and the recipient\'s country are skipped. Earliest date you can need it: ' +
      esc(fmtDay(win.earliest_date_needed)) + ".</p></div>"
    );
  }

  function placeOrder(cart, recipient, date) {
    var sender = load("sender") || state.me.sender_defaults;
    var body = {
      cart_id: cart.id,
      sender: sender,
      recipient: {
        name: recipient.name,
        address: recipient.address,
        city: recipient.city,
        location_type: recipient.location_type,
        contact: recipient.contact,
        country: recipient.country
      },
      date_needed: date,
      purpose: recipient.purpose,
      headcount: recipient.headcount
    };
    var box = byId("order-error");
    box.innerHTML = "";
    api("/orders", { method: "POST", body: body }).then(function (r) {
      if (r.status === 201) {
        forgetCart();
        forget("recipient");
        forget("date");
        return refreshCart().then(function () {
          location.href = "placed.html?id=" + r.data.id;
        });
      }
      var d = r.data || {};
      var extra = d.purpose_question
        ? '<p class="mt8">' + esc(d.purpose_question) + ' <a href="recipient.html">Change the recipient</a></p>'
        : "";
      box.innerHTML = '<div class="notice warn" role="alert"><span class="eyebrow">Not placed</span>' + esc(messageOf(r)) + extra + "</div>";
    });
  }

  // Step 5 (placed) and the order page share one view.
  function pageOrderView(main, step) {
    var id = new URLSearchParams(location.search).get("id");
    if (!id) return renderInto(main, header("Orders", "Order") + '<p class="empty">Choose an order from <a href="orders.html">your orders</a>.</p>');
    return api("/orders/" + id).then(function (r) {
      if (!r.ok) return renderInto(main, errorNotice(messageOf(r)));
      var o = r.data;
      var freeMinutes = o.cancel_free_minutes || CANCEL_MINUTES_FALLBACK;
      var placed = toDate(o.placed_at);
      var eyebrow = step ? "Step 5 of 5 · Order placed" : "Order · " + (STATUS_LABELS[o.status] || o.status);
      var title = step
        ? "Order " + o.ref + (o.status === "cancelled" ? " is cancelled" : " is placed")
        : "Order " + o.ref;
      var items = o.lines.map(function (l) {
        var n = lineName(l);
        return "<tr><td>" + esc(n.name) + "</td><td>" + esc(n.variant) + '</td><td class="num">' + l.quantity + "</td></tr>";
      }).join("");
      var cancellable = o.status === "placed" || o.status === "flagged";
      var tracking = o.tracking_number
        ? '<p>Tracking number <strong>' + esc(o.tracking_number) + "</strong> with " + esc(o.carrier || "the carrier") + ".</p>"
        : '<p>No tracking number yet. Expected by ' + esc(fmtDay(o.ship_by)) + ", our shipping schedule. The warehouse's own estimate is not connected in this demo, so no earlier date is shown.</p>";

      var html =
        '<div class="stack narrow">' +
        header(eyebrow, title) +
        (o.status === "flagged" ? '<div class="notice"><span class="eyebrow">Placed</span>The People team reviews larger orders after they are placed. Nothing is needed from you.</div>' : "") +
        (o.status === "cancelled" ? '<div class="notice"><span class="eyebrow">Cancelled</span>This order was cancelled. Its stock was released.</div>' : "") +
        (step ? '<div class="card"><p class="serif">You and the recipient will both get a receipt listing the items. Tracking emails go out automatically when the warehouse sends the parcel.</p></div>' : "") +
        '<div class="card"><p class="eyebrow" id="cancel-label"></p>' +
        '<p class="serif" id="cancel-text"></p>' +
        '<div class="btn-row"><button type="button" class="btn" id="cancel-order"' + (cancellable ? "" : " disabled") + ">Cancel order</button>" +
        '<button type="button" class="btn secondary" id="contact-btn">Contact</button></div>' +
        '<p class="small" id="cancel-error" role="alert"></p></div>' +
        '<div class="card"><p class="eyebrow">Tracking</p>' + tracking +
        '<p class="mono">Ship by ' + esc(fmtDay(o.ship_by)) + " · needed by " + esc(fmtDay(o.date_needed)) + "</p></div>" +
        '<div class="card"><p class="eyebrow">Items</p><table class="table"><tbody>' + items + "</tbody></table></div>" +
        '<div class="card row-wrap">' +
        '<div class="party"><p class="eyebrow">Sender</p><p>' + esc(o.sender.name) + "<br>" + esc(o.sender.email) + "<br>" + esc(o.sender.team || "") + "</p></div>" +
        '<div class="party"><p class="eyebrow">Recipient</p><p>' + esc(o.recipient.name) + "<br>" + esc(o.recipient.address) + "<br>" + esc(o.recipient.contact) + "</p></div></div>" +
        '<div class="card"><p class="eyebrow">What happens next</p><ol class="checklist">' +
        "<li>The warehouse picks and ships by " + esc(fmtDay(o.ship_by)) + ".</li>" +
        "<li>The tracking number is emailed to you and to the recipient.</li>" +
        "<li>Cancel free within " + freeMinutes + " minutes of placing. After that, until " + esc(o.cancel_cutoff ? fmtDay(o.cancel_cutoff.slice(0, 10)) : "the cut-off") + ", before shipping is scheduled.</li>" +
        "<li>Questions go to the help chat, which passes anything it cannot answer to the People team.</li></ol></div>" +
        '<div class="btn-row"><a class="btn secondary" href="orders.html">All orders</a><a class="btn secondary" href="index.html">Back to shop</a></div>' +
        "</div>";
      renderInto(main, html);

      // The countdown belongs to this render only; a re-render (after a cancel, say) starts a new one.
      var label = byId("cancel-label");
      var text = byId("cancel-text");
      function tick() {
        if (!label.isConnected) return;
        var end = placed ? new Date(placed.getTime() + freeMinutes * 60000) : null;
        var left = end ? end - new Date() : -1;
        if (cancellable && left > 0) {
          var mins = Math.floor(left / 60000);
          var secs = Math.floor((left % 60000) / 1000);
          label.textContent = "Cancel window · " + freeMinutes + " minutes · " + mins + ":" + pad(secs) + " left";
          text.textContent = "Free to cancel now. After the window, you can cancel until " + (o.cancel_cutoff ? fmtDay(o.cancel_cutoff.slice(0, 10)) : "the cut-off") + ".";
        } else {
          label.textContent = "Cancel window · " + freeMinutes + " minutes · closed";
          text.textContent = cancellable
            ? "You can still cancel until " + (o.cancel_cutoff ? fmtDay(o.cancel_cutoff.slice(0, 10)) : "the cut-off") + "."
            : "This order can no longer be cancelled from the page.";
        }
        if (left > 0 && cancellable) setTimeout(tick, 1000);
      }
      tick();

      byId("cancel-order").addEventListener("click", function () {
        api("/orders/" + o.id + "/cancel", { method: "POST" }).then(function (c) {
          if (!c.ok) {
            byId("cancel-error").textContent = messageOf(c);
            return;
          }
          toast("Order " + o.ref + " is cancelled.");
          pageOrderView(main, step);
        });
      });
      byId("contact-btn").addEventListener("click", function () {
        slackPrepare({
          title: "Message the People team about " + o.ref,
          to: "People team (Slack)",
          text: "Hi, I have a question about order " + o.ref + " (" + o.lines.map(function (l) { return l.quantity + " × " + l.product; }).join(", ") + "). Can you help?"
        });
      });
    });
  }

  // Order history: the shared cells of the member table (order-history.html) and the People team's Admin table.
  // Each cell reads only fields the orders API gives; a field it does not give is left out, not invented.
  function historyRef(o) {
    return '<a href="order.html?id=' + o.id + '">' + esc(o.ref) + "</a>";
  }
  function historyPlaced(o) {
    return o.placed_at ? fmtDay(o.placed_at.slice(0, 10)) : "not placed";
  }
  function historyItems(o) {
    return o.lines.map(function (l) {
      var n = lineName(l);
      return l.quantity + " × " + esc(n.name) + (n.variant ? " (" + esc(n.variant) + ")" : "");
    }).join("<br>");
  }
  function historyWindow(o) {
    return (o.ship_by ? "Ship by " + esc(fmtDay(o.ship_by)) : "No ship date") + "<br>Needed by " + esc(fmtDay(o.date_needed));
  }
  function historyStatus(o) {
    return esc(STATUS_LABELS[o.status] || o.status);
  }

  // Order history, member view: the signed-in person's own orders, newest first (the API returns them so).
  function pageOrderHistory(main) {
    return api("/orders").then(function (r) {
      if (!r.ok) return renderInto(main, errorNotice(messageOf(r)));
      var rows = r.data.map(function (o) {
        return (
          "<tr><td>" + historyRef(o) + "</td><td>" + historyPlaced(o) + "</td><td>" + historyItems(o) + "</td><td>" + esc(o.recipient.name) +
          "</td><td>" + historyWindow(o) + "</td><td>" + historyStatus(o) +
          '</td><td><button type="button" class="btn secondary small" data-again="' + o.id + '">Order again</button></td></tr>'
        );
      }).join("");
      renderInto(
        main,
        '<div class="stack">' +
          header("Orders", "Order history", "Your past orders, newest first.") +
          (r.data.length
            ? '<table class="table"><thead><tr><th>Order</th><th>Date placed</th><th>Items</th><th>Recipient</th><th>Delivery window</th><th>Status</th><th></th></tr></thead><tbody>' + rows + "</tbody></table>"
            : '<p class="empty">No past orders yet. <a href="index.html">Go to the shop</a>.</p>') +
          '<div class="btn-row"><a class="btn secondary" href="orders.html">Your orders</a></div></div>'
      );
      main.querySelectorAll("[data-again]").forEach(function (button) {
        button.addEventListener("click", function () {
          var order = r.data.filter(function (o) { return String(o.id) === button.getAttribute("data-again"); })[0];
          reorderPastOrder(order);
        });
      });
    });
  }

  // Order again for a past order: the same items become basket lines, as the kit cards' Order again does. A line
  // above what is in stock is cut to what is in stock, and a line with none left is left out, so the basket shows what fits.
  // Then the basket opens; it is the one basket the product pages add to.
  function reorderPastOrder(order) {
    return loadCatalogue().then(function (cat) {
      var lines = [];
      order.lines.forEach(function (l) {
        var entry = cat.bySku[l.sku];
        var open = entry ? Math.max(entry.variant.available, 0) : 0;
        var qty = Math.min(l.quantity, open);
        if (qty > 0) lines.push({ sku: l.sku, quantity: qty });
      });
      if (!lines.length) return toast("None of the items in " + order.ref + " is in stock right now.");
      return addToCart(lines).then(function (r) {
        if (!r.ok) return toast(r.message);
        location.href = "cart.html";
      });
    });
  }

  // Admin: every order across the store, for the People team only (the Admin page adds this section for them).
  // Same columns as the member table, plus who placed each order and the office or venue it went to.
  function adminOrdersHtml(orders) {
    if (!orders.length) return '<p class="empty">No orders yet.</p>';
    var rows = orders.map(function (o) {
      var placer = o.placed_by
        ? esc(o.placed_by.name) + "<br><span class=\"small muted\">" + esc(o.placed_by.email) + "</span>"
        : "Starter kit, from onboarding";
      return (
        "<tr><td>" + historyRef(o) + "</td><td>" + historyPlaced(o) + "</td><td>" + historyItems(o) + "</td><td>" + esc(o.recipient.name) +
        "</td><td>" + historyWindow(o) + "</td><td>" + historyStatus(o) + "</td><td>" + placer + "</td><td>" + esc(venueOf(o)) + "</td></tr>"
      );
    }).join("");
    return '<table class="table"><thead><tr><th>Order</th><th>Date placed</th><th>Items</th><th>Recipient</th><th>Delivery window</th><th>Status</th><th>Placed by</th><th>Office or venue</th></tr></thead><tbody>' + rows + "</tbody></table>";
  }

  // The office or venue an order went to. A home address is not shown on the Admin page.
  function venueOf(o) {
    if (o.kit_office) return o.kit_office;
    var r = o.recipient || {};
    if (r.location_type === "office") return "Office: " + (r.address || "");
    if (r.location_type === "event") return "Venue: " + (r.address || "");
    if (r.location_type === "home") return "Home delivery";
    return r.location_type ? "Other" : "";
  }

  // Orders list
  function pageOrders(main) {
    return api("/orders").then(function (r) {
      if (!r.ok) return renderInto(main, errorNotice(messageOf(r)));
      var rows = r.data.map(function (o) {
        var count = o.lines.reduce(function (sum, l) { return sum + l.quantity; }, 0);
        return (
          '<tr><td><a href="order.html?id=' + o.id + '">' + esc(o.ref) + "</a></td><td>" + esc(STATUS_LABELS[o.status] || o.status) +
          "</td><td>" + esc(fmtDay(o.date_needed)) + '</td><td class="num">' + count + "</td></tr>"
        );
      }).join("");
      renderInto(
        main,
        '<div class="stack">' +
          header("Orders", "Your orders") +
          '<p class="small"><a href="order-history.html">See order history</a></p>' +
          (r.data.length
            ? '<table class="table"><thead><tr><th>Order</th><th>Status</th><th>Needed by</th><th class="num">Items</th></tr></thead><tbody>' + rows + "</tbody></table>"
            : '<p class="empty">No orders yet.</p>') +
          '<div class="btn-row"><a class="btn" href="cart.html">Your cart</a></div></div>'
      );
    });
  }

  // Customer gifting: three kits and a custom request
  function pageGifting(main) {
    return api("/gifting/bundles").then(function (r) {
      if (!r.ok) return renderInto(main, errorNotice(messageOf(r)));
      var cards = r.data.map(function (b, i) {
        return (
          '<div class="card grow">' + "<h2>Kit " + (i + 1) + "</h2>" +
          '<p class="serif">' + esc(b.audience) + "</p>" +
          '<p class="mono">Contents ' + esc(b.contents_status) + "</p>" +
          '<div class="mt-auto"><button type="button" class="btn" data-kit="' + esc(b.id) + '">Choose Kit ' + (i + 1) + "</button></div></div>"
        );
      }).join("");
      renderInto(
        main,
        '<div class="stack">' +
          header("Customer gifting", "Customer gifting", "Three kits for customers. Contents are still being confirmed.") +
          '<div class="kit-row">' + cards + "</div>" +
          '<div><button type="button" class="btn secondary" id="custom-open">Need something different? Custom request</button></div>' +
          '<div id="gift-form"></div></div>'
      );
      main.querySelectorAll("[data-kit]").forEach(function (b) {
        b.addEventListener("click", function () {
          var bundle = b.getAttribute("data-kit");
          var name = b.textContent.replace("Choose ", "");
          giftForm(main, bundle, name);
        });
      });
      byId("custom-open").addEventListener("click", function () { giftForm(main, null, "custom request"); });
    });
  }

  function giftForm(main, bundle, label) {
    var box = byId("gift-form");
    box.innerHTML =
      '<div class="card cw560"><p class="eyebrow">Request · ' + esc(label) + "</p>" +
      '<form class="form" id="gift-request" novalidate>' +
      '<div class="field"><label class="label" for="g-details">What do you need *</label><textarea id="g-details" maxlength="2000"></textarea></div>' +
      field("g-contact", "Contact, email or phone *", state.me.email, "text") +
      field("g-needed", "Needed by (optional)", "", "date") +
      '<p class="small muted" id="gift-error" role="alert"></p>' +
      '<div class="btn-row"><button class="btn" type="submit">Send to the People team</button></div></form></div>';
    byId("gift-request").addEventListener("submit", function (e) {
      e.preventDefault();
      var details = byId("g-details").value.trim();
      var contact = byId("g-contact").value.trim();
      if (!details || contact.length < 3) {
        byId("gift-error").textContent = "Describe what you need and add a contact.";
        return;
      }
      var needed = byId("g-needed").value || null;
      api("/gifting/requests", { method: "POST", body: { bundle: bundle, details: details, contact: contact, needed_by: needed } }).then(function (r) {
        if (!r.ok) return (byId("gift-error").textContent = messageOf(r));
        box.innerHTML = '<div class="notice"><span class="eyebrow">Sent</span>Sent to the People team. Request ' + r.data.request_id + ". They reply by email or in the help chat.</div>";
      });
    });
    box.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  // Help chat: the same conversation in the side panel and on the Help page.
  var HELP_OPTIONS = [
    ["Wrong quantity", "I ordered the wrong quantity."],
    ["Cancel an order", "How do I cancel an order?"],
    ["Where is my order", "Where is my order?"],
    ["Stock", "Is this in stock?"],
    ["Office delivery", "Can I send to an office?"]
  ];

  function helpLog() {
    return load("help") || [
      { who: "agent", text: "Hi, I am Merch help." },
      { who: "agent", text: "What do you need from your order?", options: true }
    ];
  }

  function helpThreadHtml(log, busy) {
    return log.map(function (m) {
      if (m.who === "me") return '<div class="bubble me">' + esc(m.text) + "</div>";
      var chips = m.options
        ? '<div class="option-chips">' + HELP_OPTIONS.map(function (o) {
            return '<button type="button" class="chip" data-help-option="' + esc(o[1]) + '"' + (busy ? " disabled" : "") + ">" + esc(o[0]) + " ›</button>";
          }).join("") + "</div>"
        : "";
      var tag = m.escalated ? '<span class="tag">Passed to the People team</span>' : "";
      return '<div class="bubble-row"><img class="bot-avatar" src="assets/help-bot.png" alt="" width="28" height="28"><div class="bubble">' + esc(m.text) + tag + "</div></div>" + chips;
    }).join("");
  }

  var helpBusy = false;

  // Someone is "really struggling" when the chat could not answer their last two messages.
  function helpStruggling(log) {
    var agents = log.filter(function (m) { return m.who === "agent"; });
    var last = agents.slice(-2);
    return last.length === 2 && last.every(function (m) { return !!m.escalated; });
  }

  function escalateButton(id) {
    return '<button type="button" class="btn secondary small" id="' + id + '">Pass to the People team</button>';
  }

  function renderHelp() {
    var log = helpLog();
    var struggling = helpStruggling(log);
    var panelSlot = byId("help-escalate-slot");
    if (panelSlot) {
      panelSlot.innerHTML = struggling ? escalateButton("help-escalate") : "";
      var pe = byId("help-escalate");
      if (pe) pe.addEventListener("click", function () { askHelp("Please pass this to the People team.", true); });
    }
    var pageSlot = byId("help-page-escalate-slot");
    if (pageSlot) {
      pageSlot.innerHTML = struggling ? escalateButton("help-page-escalate") : "";
      var pge = byId("help-page-escalate");
      if (pge) pge.addEventListener("click", function () { askHelp("Please pass this to the People team.", true); });
    }
    ["help-thread", "help-main-thread"].forEach(function (id) {
      var el = byId(id);
      if (!el) return;
      el.innerHTML = helpThreadHtml(log, helpBusy);
      el.querySelectorAll("[data-help-option]").forEach(function (b) {
        b.addEventListener("click", function () { askHelp(b.getAttribute("data-help-option"), false); });
      });
      el.scrollTop = el.scrollHeight;
    });
  }

  function askHelp(text, escalate) {
    if (helpBusy) return;
    var log = helpLog();
    log.push({ who: "me", text: text });
    helpBusy = true;
    store("help", log);
    renderHelp();
    api("/help/messages", { method: "POST", body: { message: text } }).then(function (r) {
      helpBusy = false;
      if (!r.ok) {
        log.push({ who: "agent", text: messageOf(r) });
      } else {
        log.push({ who: "agent", text: r.data.reply, escalated: !!r.data.escalated });
      }
      store("help", log);
      renderHelp();
    });
  }

  function pageHelp(main) {
    renderInto(
      main,
      '<div class="stack">' +
        header("Help", "Merch help", "Help gives answers about orders, stock and the office rule. It cannot change an order.") +
        '<div class="help-thread cw560" id="help-main-thread"></div>' +
        '<div class="btn-row" id="help-page-escalate-slot"></div>' +
        '<form class="help-form cw560" id="help-page-form"><input class="input" id="help-page-input" maxlength="1000" placeholder="Ask about an order" aria-label="Message to help"><button class="btn small" type="submit">Send</button></form>' +
        '<div class="card cw560"><p class="eyebrow">If the chat cannot solve it</p>' +
        '<p class="serif">It passes to the People team, who reply in this chat.</p></div></div>'
    );
    // Same rule on the page (see renderHelp).
    byId("help-page-form").addEventListener("submit", function (e) {
      e.preventDefault();
      var input = byId("help-page-input");
      var text = input.value.trim();
      if (!text) return;
      input.value = "";
      askHelp(text, false);
    });
    renderHelp();
  }

  // People team admin (managers see KPIs and stock; the People team sees everything)
  function pageAdmin(main) {
    if (!isPeople() && !isManager()) {
      return renderInto(main, header("Admin", "Admin") + errorNotice("This page is for the People team and managers."));
    }
    var people = isPeople();
    var periodState = { period: "month" };
    renderInto(main, '<div class="stack" id="admin-root"><div>' +
      header("Admin", "Admin") + (people ? '<p class="mono mt10">Cost visible to People team only</p>' : "") + "</div>" +
      adminPagesHtml() +
      '<div id="admin-kpis"></div><div id="admin-flags"></div><div id="admin-stock"></div>' +
      (people ? '<div id="admin-orders"></div>' : "") +
      (people ? '<div class="two-col"><div id="admin-spend"></div><div id="admin-batch"></div></div>' : "") +
      "</div>");

    api("/admin/kpis").then(function (r) {
      if (!r.ok) return (byId("admin-kpis").innerHTML = errorNotice(messageOf(r)));
      var k = r.data;
      var spend = people
        ? '<div class="card flex1"><p class="mono">Month-over-month increase in spend</p><span class="value">' +
          (k.month_over_month_spend_increase_pct === null || k.month_over_month_spend_increase_pct === undefined
            ? "No comparison yet" : esc(k.month_over_month_spend_increase_pct) + "%") + "</span></div>"
        : "";
      byId("admin-kpis").innerHTML =
        '<div class="kpis">' +
        '<div class="card flex1"><p class="mono">Average time on website per user</p><span class="value">' + esc(k.average_minutes_on_site_per_user) + " min</span></div>" +
        '<div class="card flex1"><p class="mono">Requests to People team, last 7 days</p><span class="value">' + esc(k.weekly_requests_to_people_team) + "</span></div>" +
        spend +
        '<div class="card flex1"><p class="mono">Orders to the office this week</p><span class="value">' + esc(k.orders_to_office_this_week) +
        '</span><span class="small muted">Not by the People team: ' + esc(k.orders_to_office_not_by_people_team_this_week) + " (target 0)</span></div>" +
        "</div>";
    });

    if (people) {
      api("/admin/flags?status=pending").then(function (r) {
        var box = byId("admin-flags");
        if (!r.ok) return (box.innerHTML = errorNotice(messageOf(r)));
        if (!r.data.length) {
          return (box.innerHTML = '<p class="eyebrow mb10">Flags to decide</p><p class="empty">No flags are waiting for a decision.</p>');
        }
        box.innerHTML = '<p class="eyebrow mb10">Flags to decide</p><div class="stack sm">' +
          r.data.map(function (f) {
            var breaches = Object.keys(f.breaches || {}).map(function (name) {
              return esc(name) + " × " + f.breaches[name] + " (over " + f.threshold + ")";
            }).join(", ");
            var c = f.context || {};
            var team = c.sender_team || "the ordering team";
            var missing = (c.missing || []).length ? '<span class="stock-msg">Missing: ' + esc(c.missing.join(", ")) + "</span>" : "";
            return (
              '<div class="card"><img class="flag-bot" src="assets/flag-bot.webp" alt="" width="64"><p class="eyebrow">' + esc(f.order_ref) + " · " + esc(team) + "</p>" +
              "<h3>" + breaches + "</h3>" +
              '<p class="serif">' + esc(c.purpose || "No purpose given") + " · needed by " + esc(fmtDay(c.date_needed)) +
              (c.headcount ? " · " + c.headcount + " people" : "") + "</p>" + missing +
              '<div class="btn-row"><button type="button" class="btn secondary" data-message="' + f.id + '">' +
              esc(c.sender_team ? "Message " + c.sender_team + " manager" : "Message the ordering team's manager") + "</button></div></div>"
            );
          }).join("") + "</div>";
        // The message goes to the manager of the team that ordered. The People team does not contact the orderer.
        box.querySelectorAll("[data-message]").forEach(function (b) {
          b.addEventListener("click", function () {
            var f = r.data.filter(function (x) { return String(x.id) === b.getAttribute("data-message"); })[0];
            var team = (f.context && f.context.sender_team) || "the ordering team";
            slackPrepare({
              title: "Message the " + team + " manager",
              to: team + " manager (Slack)",
              text: "Hi, order " + f.order_ref + " from your team is over the flag threshold. Could you follow up with the person who ordered and confirm the purpose and quantity? The People team does not contact the orderer directly."
            });
          });
        });
      });
    }

    if (people) {
      api("/admin/orders").then(function (r) {
        var box = byId("admin-orders");
        if (!r.ok) return (box.innerHTML = errorNotice(messageOf(r)));
        box.innerHTML = '<p class="eyebrow mb10">Order history · every order, newest first</p>' + adminOrdersHtml(r.data);
      });
    }

    api("/admin/stock").then(function (r) {
      var box = byId("admin-stock");
      if (!r.ok) return (box.innerHTML = errorNotice(messageOf(r)));
      var rows = r.data.map(function (s) {
        var label = STOCK_LABELS[s.status] || s.status;
        var extra = s.status === "out_of_stock" && s.lead_time_days ? ", " + s.lead_time_days + " days" : "";
        return (
          '<tr class="' + (s.status === "out_of_stock" ? "out" : "") + '"><td class="mono">' + esc(s.sku) + "</td><td>" + esc(s.product + " · " + (s.colour || "") + " " + (s.size || "")) +
          '</td><td class="num">' + s.available + "</td><td>" + esc(label + extra) + "</td><td>" + esc(s.insight ? s.insight.action : "") + "</td></tr>"
        );
      }).join("");
      box.innerHTML =
        '<p class="eyebrow mb10">Warehouse stock · out of stock first</p>' +
        '<table class="table"><thead><tr><th>SKU</th><th>Item</th><th class="num">Available</th><th>Status</th><th>Next step</th></tr></thead><tbody>' +
        rows + "</tbody></table>";
    });

    if (people) {
      var spendBox = byId("admin-spend");
      var drawSpend = function () {
        api("/admin/spend?period=" + periodState.period).then(function (r) {
          if (!r.ok) return (spendBox.innerHTML = errorNotice(messageOf(r)));
          var d = r.data;
          var label = periodState.period === "month" ? fmtMonth(parseDay(d.from)) : parseDay(d.from).getFullYear() + " year to date";
          var total = (d.total_cents / 100).toLocaleString("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 0 });
          var rows = d.teams.map(function (t) {
            return "<tr><td>" + esc(t.team) + '</td><td class="num">' + esc((t.spend_cents / 100).toLocaleString("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 0 })) +
              '</td><td class="num">' + esc(t.share_pct) + "%</td></tr>";
          }).join("");
          spendBox.innerHTML =
            '<p class="eyebrow mb10">Spend · ' + esc(label) + "</p>" +
            '<div class="segment" role="group" aria-label="Spend period">' +
            '<button type="button" data-period="month" aria-pressed="' + (periodState.period === "month") + '">Month</button>' +
            '<button type="button" data-period="year" aria-pressed="' + (periodState.period === "year") + '">Year</button></div>' +
            '<table class="table mt12"><thead><tr><th>Team</th><th class="num">Spend</th><th class="num">Share</th></tr></thead><tbody>' + rows +
            '<tr class="total"><td>Total</td><td class="num">' + esc(total) + '</td><td class="num">100%</td></tr></tbody></table>' +
            '<p class="small muted mt8">Charges minus refunds from the budget ledger. Refunds count in the month they were made.</p>';
          spendBox.querySelectorAll("[data-period]").forEach(function (b) {
            b.addEventListener("click", function () {
              periodState.period = b.getAttribute("data-period");
              drawSpend();
            });
          });
        });
      };
      drawSpend();

      api("/admin/batch?office=" + encodeURIComponent("San Francisco")).then(function (r) {
        var box = byId("admin-batch");
        if (!r.ok) return (box.innerHTML = errorNotice(messageOf(r)));
        var d = r.data;
        var stale = d.stale
          ? '<div class="notice warn"><span class="eyebrow">Headcount</span>Headcount was last confirmed ' + esc(fmtDay(d.headcount_confirmed_on)) + ". " + esc(d.stale_message || "") + "</div>"
          : "";
        var head = '<tr><th>Item</th>' + SIZES.map(function (s) { return '<th class="num">' + s + "</th>"; }).join("") + '<th class="num">Total</th></tr>';
        var body = (d.items || []).map(function (it) {
          return "<tr><td>" + esc(it.item) + "</td>" + SIZES.map(function (s) { return '<td class="num">' + (it.counts[s] || 0) + "</td>"; }).join("") + '<td class="num"><strong>' + it.total + "</strong></td></tr>";
        }).join("");
        var totals = d.totals || { counts: {}, total: 0 };
        var foot = '<tr class="total"><td>Total</td>' + SIZES.map(function (s) { return '<td class="num">' + (totals.counts[s] || 0) + "</td>"; }).join("") + '<td class="num">' + totals.total + "</td></tr>";
        box.innerHTML =
          '<p class="eyebrow mb10">Office batch · San Francisco</p>' +
          stale +
          (d.message ? '<p class="empty">' + esc(d.message) + "</p>" :
            '<table class="table"><thead>' + head + "</thead><tbody>" + body + foot + "</tbody></table>") +
          '<p class="small muted my8">Sizes count only for employees who agreed. ' + (d.headcount ? d.headcount.consented + " of " + d.headcount.employees + " consented." : "") + "</p>" +
          '<div class="btn-row"><button type="button" class="btn" id="send-vendor">Send to vendor</button>' +
          '<button type="button" class="btn secondary" id="open-sheet">Open headcount sheet</button></div>';
        byId("send-vendor").addEventListener("click", function () {
          connectedOnly("Send the batch to the vendor", "In the connected version the People team confirms this batch, and then it goes to the vendor.");
        });
        byId("open-sheet").addEventListener("click", function () {
          connectedOnly("Open the headcount sheet", "The connected version opens the sizes sheet. Sizes arrive by the sheet import (CSV) for now.");
        });
      });
    }
  }

  // ---- screens added for the demo (DECISIONS.md, "Added 20 Dec 2026") ---------------------
  // Each page calls the endpoint the connected version would call and shows what the API returns. Check-offs,
  // approvals, overrides and decisions go to the API, against the seeded demo database. Nothing leaves the demo.

  var DEMO_OFFICES = ["San Francisco", "London"]; // the two offices in seed.py
  var SAMPLE_SHEET_URL = "assets/sizes_sheet_sample.csv"; // a copy of data/sizes_sheet.csv (a test checks they match)
  var FULFIL_LABELS = { on_site: "Assembled on site", ship: "Ship" };
  var TASK_KIND_LABELS = { assemble_kit_on_site: "Assemble kit on site", ship_kit: "Ship kit", confirm_home_office: "Confirm home office" };
  var TODO_LABELS = { open: "Open", appropriately_onboarded: "Appropriately onboarded" };
  var TASK_LABELS = { open: "Open", done: "Done", cancelled: "Cancelled" };
  var FLAG_LABELS = { pending: "Waiting for the People team", approved: "Approved", declined: "Declined" };
  var RECON_LABELS = { event_conflict: "Event came again with other details", tracking_replaced: "New tracking number" };

  // The Admin page's section list. Each link shows only to the roles it is for.
  var ADMIN_PAGES = [
    { href: "people-onboarding.html", label: "Onboarding", roles: ["people_team"] },
    { href: "people-starter-kits.html", label: "Starter kits", roles: ["people_team"] },
    { href: "people-tasks.html", label: "Tasks", roles: ["people_team"] },
    { href: "people-sizes-import.html", label: "Sizes import", roles: ["people_team"] },
    { href: "people-employees.html", label: "Employees", roles: ["people_team"] },
    { href: "people-reconciliation.html", label: "Reconciliation", roles: ["people_team"] },
    { href: "team.html", label: "Team", roles: ["manager"] }
  ];

  function adminPagesHtml() {
    var links = ADMIN_PAGES.filter(function (p) { return p.roles.indexOf(state.me.role) >= 0; });
    if (!links.length) return "";
    return '<div class="card"><p class="eyebrow">Pages</p><div class="btn-row">' +
      links.map(function (p) { return '<a class="btn secondary small" href="' + p.href + '">' + esc(p.label) + "</a>"; }).join("") +
      "</div></div>";
  }

  function screen(eyebrow, title, sub, body) {
    return '<div class="stack">' + header(eyebrow, title, sub) + body +
      '<p class="small muted">Demo data from the seeded database.</p></div>';
  }

  function refused(main, title, who) {
    renderInto(main, '<div class="stack">' + header("Admin", title) + errorNotice("This page is for " + who + ".") + "</div>");
  }

  // A write to the API. On success calls done(data); otherwise shows the API's message.
  function change(path, body, done) {
    return api(path, { method: "POST", body: body }).then(function (r) {
      if (!r.ok) return toast(messageOf(r));
      if (done) done(r.data);
    });
  }

  function countRow(label, n) {
    return "<tr><td>" + esc(label) + '</td><td class="num">' + esc(n) + "</td></tr>";
  }

  // My sizes (employee). The signed-in person's own row, read only.
  function pageMySizes(main) {
    return api("/me/sizes").then(function (r) {
      if (!r.ok) return renderInto(main, errorNotice(messageOf(r)));
      var s = r.data;
      var kept = s.on_file && s.consent;
      var body = kept
        ? '<div class="card cw560"><table class="table"><thead><tr><th>Item</th><th>Your size</th></tr></thead><tbody>' +
          "<tr><td>T-shirt</td><td>" + esc(s.t_shirt_size || "Not set") + "</td></tr>" +
          "<tr><td>Hoodie</td><td>" + esc(s.hoodie_size || "Not set") + "</td></tr>" +
          '</tbody></table><p class="small muted">Last updated ' + esc(fmtDay(s.updated_on)) + "</p></div>"
        : '<div class="card cw560"><p class="serif">' +
          (s.on_file ? "No sizes are kept for you, because you did not agree to share them." : "No sizes are on file for you yet.") +
          "</p></div>";
      renderInto(
        main,
        screen(
          "Employee · read only",
          "My sizes",
          "Your sizes are kept and used for event merch. You can see only your own.",
          body +
            '<p class="serif cw560">This page is read only.</p>' +
            '<div class="btn-row"><a class="btn" href="index.html">Go to the shop</a></div>'
        )
      );
    });
  }

  // Team (manager). The team's flags, read only, and its headcount as counts. No names, costs or individual sizes.
  function pageTeam(main) {
    if (!isManager()) return refused(main, "Team", "managers");
    return Promise.all([api("/admin/headcount"), api("/admin/flags?status=all")]).then(function (res) {
      var heads = res[0];
      var flags = res[1];
      var headBox = !heads.ok
        ? errorNotice(messageOf(heads))
        : heads.data.length
          ? heads.data.map(function (t) {
            return '<div class="kpis"><div class="card flex1"><p class="mono">Headcount · ' + esc(t.team) + '</p><span class="value">' + esc(t.headcount) +
              '</span></div><div class="card flex1"><p class="mono">Agreed to share sizes</p><span class="value">' + esc(t.consented) + "</span></div></div>";
          }).join("")
          : '<p class="empty">No one is recorded on your team yet.</p>';
      var flagBox = !flags.ok
        ? errorNotice(messageOf(flags))
        : flags.data.length
          ? '<table class="table"><thead><tr><th>Order</th><th>Status</th><th>Over the threshold</th><th>Purpose</th><th>Needed by</th><th class="num">Headcount</th></tr></thead><tbody>' +
            flags.data.map(function (f) {
              var c = f.context || {};
              var over = Object.keys(f.breaches || {}).map(function (name) { return esc(name) + " × " + f.breaches[name]; }).join("<br>");
              var headcount = c.headcount === null || c.headcount === undefined ? "Not given" : c.headcount;
              return "<tr><td>" + esc(f.order_ref) + "</td><td>" + esc(FLAG_LABELS[f.status] || f.status) + "</td><td>" + over +
                "</td><td>" + esc(c.purpose || "Not given") + "</td><td>" + esc(fmtDay(c.date_needed)) + '</td><td class="num">' + esc(headcount) + "</td></tr>";
            }).join("") + "</tbody></table>"
          : '<p class="empty">No flags for your team.</p>';
      renderInto(
        main,
        screen(
          "Manager · read only",
          "Team",
          "Your team's flagged orders and headcount. Counts only: no names, and no costs.",
          '<div class="stack sm"><p class="eyebrow">Headcount</p>' + headBox + "</div>" +
            '<div class="stack sm"><p class="eyebrow">Flagged orders</p>' + flagBox + "</div>"
        )
      );
    });
  }

  // Onboarding (People team). Each starter's to-do; check-off closes it.
  function pageOnboarding(main) {
    if (!isPeople()) return refused(main, "Onboarding", "the People team");
    return api("/admin/onboarding?status=all").then(function (r) {
      if (!r.ok) return renderInto(main, errorNotice(messageOf(r)));
      var rows = r.data.map(function (t) {
        var kit = t.kit ? esc(t.kit.order_ref) + " · " + esc(STATUS_LABELS[t.kit.status] || t.kit.status) : "No kit";
        var action = t.status === "open"
          ? '<button type="button" class="btn secondary small" data-check="' + t.id + '">Check off</button>'
          : '<span class="small muted">Checked off</span>';
        return "<tr><td>" + esc(t.name) + '<br><span class="mono">' + esc(t.employee_id) + "</span></td><td>" + esc(t.office) +
          "</td><td>" + esc(fmtDay(t.start_date)) + "</td><td>" + kit + '</td><td class="num">' + esc(t.open_tasks) + "</td><td>" +
          esc(TODO_LABELS[t.status] || t.status) + "</td><td>" + action + "</td></tr>";
      }).join("");
      renderInto(
        main,
        screen(
          "People team · onboarding",
          "Onboarding",
          "Check a to-do off once the starter's kit work is done.",
          r.data.length
            ? '<table class="table"><thead><tr><th>Starter</th><th>Office</th><th>Start date</th><th>Starter kit</th><th class="num">Open tasks</th><th>To-do</th><th></th></tr></thead><tbody>' +
              rows + "</tbody></table>"
            : '<p class="empty">No one is in onboarding yet.</p>'
        )
      );
      main.querySelectorAll("[data-check]").forEach(function (b) {
        b.addEventListener("click", function () {
          change("/admin/onboarding/" + b.getAttribute("data-check") + "/check-off", undefined, function () {
            toast("Checked off.");
            pageOnboarding(main);
          });
        });
      });
    });
  }

  // The override popup: office, fulfilment or ship-by date, with a required note. Only what is changed is sent.
  function overridePopup(kit, done) {
    var offices = '<option value="">Keep as it is</option>' + DEMO_OFFICES.map(function (name) {
      return '<option value="' + esc(name) + '">' + esc(name) + "</option>";
    }).join("");
    var body =
      '<label class="field"><span class="label">Office, now ' + esc(kit.kit_office || "not set") + '</span><select id="ov-office">' + offices + "</select></label>" +
      '<label class="field"><span class="label">Fulfilment</span><select id="ov-fulfil">' +
      '<option value="">Keep as it is</option><option value="on_site">Assembled on site</option><option value="ship">Ship</option></select></label>' +
      '<label class="field"><span class="label">Ship by, for a shipped kit</span><input class="input" type="date" id="ov-ship-by"></label>' +
      '<label class="field"><span class="label">Note, required</span><textarea id="ov-note" maxlength="300" placeholder="Why this change"></textarea></label>' +
      '<p class="note">Only what you change is saved, with your note and your name. The kit stays a draft, so it can still be approved.</p>';
    popup("Override " + kit.ref, "People team · draft kit", body, [
      {
        label: "Save override",
        onClick: function (scrim, close) {
          var note = scrim.querySelector("#ov-note").value.trim();
          if (!note) return toast("Write a note. It is required.");
          var payload = { note: note };
          var office = scrim.querySelector("#ov-office").value;
          if (office) payload.office = office;
          var fulfil = scrim.querySelector("#ov-fulfil").value;
          if (fulfil) payload.fulfilment = fulfil;
          var shipBy = scrim.querySelector("#ov-ship-by").value;
          if (shipBy) payload.ship_by = shipBy;
          if (Object.keys(payload).length === 1) return toast("Change the office, the fulfilment or the ship-by date first.");
          api("/admin/starter-kits/" + kit.id + "/override", { method: "POST", body: payload }).then(function (r) {
            if (!r.ok) return toast(messageOf(r));
            close();
            toast("Override saved, with your note.");
            done();
          });
        }
      },
      { label: "Cancel", secondary: true }
    ]);
  }

  // Starter kits (People team). The kit drafts from onboarding: approve, or override. There is no decline.
  function pageStarterKits(main) {
    if (!isPeople()) return refused(main, "Starter kits", "the People team");
    return api("/orders?all=true").then(function (r) {
      if (!r.ok) return renderInto(main, errorNotice(messageOf(r)));
      var kits = r.data.filter(function (o) { return o.kind === "starter_kit"; });
      var rows = kits.map(function (o) {
        var last = (o.overrides || []).slice(-1)[0];
        var lastOverride = last
          ? esc(last.note) + '<br><span class="small muted">' + esc(last.by) + ", " + esc(fmtTime(last.at)) + "</span>"
          : "None";
        var actions = o.status === "draft_pending_approval"
          ? '<div class="btn-row"><button type="button" class="btn small" data-approve="' + o.id + '">Approve</button>' +
            '<button type="button" class="btn secondary small" data-override="' + o.id + '">Override</button></div>'
          : '<span class="small muted">None</span>';
        var shipBy = o.fulfilment === "on_site" ? "Not needed" : o.ship_by ? fmtDay(o.ship_by) : "Not set";
        return "<tr><td>" + historyRef(o) + "</td><td>" + historyStatus(o) + "</td><td>" + esc(o.kit_office || "Not set") +
          "</td><td>" + esc(FULFIL_LABELS[o.fulfilment] || "Not set") + "</td><td>" + esc(shipBy) + "</td><td>" + historyItems(o) +
          "</td><td>" + lastOverride + "</td><td>" + actions + "</td></tr>";
      }).join("");
      renderInto(
        main,
        screen(
          "People team · starter kits",
          "Starter kits",
          "Kits wait here as drafts until you approve them. Nothing is charged or reserved before approval.",
          kits.length
            ? '<table class="table"><thead><tr><th>Kit</th><th>Status</th><th>Office</th><th>Fulfilment</th><th>Ship by</th><th>Items</th><th>Last override</th><th></th></tr></thead><tbody>' +
              rows + "</tbody></table>"
            : '<p class="empty">No starter kits yet.</p>'
        )
      );
      main.querySelectorAll("[data-approve]").forEach(function (b) {
        b.addEventListener("click", function () {
          change("/admin/starter-kits/" + b.getAttribute("data-approve") + "/approve", undefined, function () {
            toast("Approved. Stock is reserved and the charge is written.");
            pageStarterKits(main);
          });
        });
      });
      main.querySelectorAll("[data-override]").forEach(function (b) {
        b.addEventListener("click", function () {
          var kit = kits.filter(function (o) { return String(o.id) === b.getAttribute("data-override"); })[0];
          if (kit) overridePopup(kit, function () { pageStarterKits(main); });
        });
      });
    });
  }

  // Tasks (People team). Each task is checked off here; a kit task waits for its kit's approval.
  function pageTasks(main) {
    if (!isPeople()) return refused(main, "Tasks", "the People team");
    return api("/admin/tasks?status=all").then(function (r) {
      if (!r.ok) return renderInto(main, errorNotice(messageOf(r)));
      var rows = r.data.map(function (t) {
        var action = t.status === "open"
          ? '<button type="button" class="btn secondary small" data-task="' + t.id + '">Check off</button>'
          : "";
        return "<tr><td>" + esc(t.title) + "</td><td>" + esc(TASK_KIND_LABELS[t.kind] || t.kind) + "</td><td>" + esc(t.office || "") +
          "</td><td>" + esc(t.employee_id || "") + "</td><td>" + esc(t.order_ref || "") + "</td><td>" +
          esc(t.due_date ? fmtDay(t.due_date) : "") + "</td><td>" + esc(TASK_LABELS[t.status] || t.status) + "</td><td>" + action + "</td></tr>";
      }).join("");
      renderInto(
        main,
        screen(
          "People team · tasks",
          "Tasks",
          "Work for the People team: kit assembly, shipping and home offices.",
          r.data.length
            ? '<table class="table"><thead><tr><th>Task</th><th>Kind</th><th>Office</th><th>Starter</th><th>Order</th><th>Due</th><th>Status</th><th></th></tr></thead><tbody>' +
              rows + "</tbody></table>"
            : '<p class="empty">No tasks yet.</p>'
        )
      );
      main.querySelectorAll("[data-task]").forEach(function (b) {
        b.addEventListener("click", function () {
          change("/admin/tasks/" + b.getAttribute("data-task") + "/check-off", undefined, function () {
            toast("Checked off.");
            pageTasks(main);
          });
        });
      });
    });
  }

  // Sizes import (People team). The bundled sample sheet is the default choice; a CSV from this computer also works.
  function pageSizesImport(main) {
    if (!isPeople()) return refused(main, "Sizes import", "the People team");
    renderInto(
      main,
      screen(
        "People team · sizes import",
        "Sizes import",
        "Upload the sizes sheet as CSV. It fills the employee records the office batch reads, and onboarding writes to the same records.",
        '<div class="card cw560"><p class="label">Choose the sheet</p>' +
          '<label class="radio-line"><input type="radio" name="sheet-source" value="sample" checked> Bundled sample sheet: 12 invented rows, six in San Francisco and six in London</label>' +
          '<label class="radio-line"><input type="radio" name="sheet-source" value="file"> A CSV file from this computer</label>' +
          '<input class="input" type="file" id="sheet-file" accept=".csv,text/csv" disabled>' +
          '<div class="btn-row"><button type="button" class="btn" id="sheet-import">Import sheet</button></div></div>' +
          '<div id="sheet-result"></div>'
      )
    );
    main.querySelectorAll('input[name="sheet-source"]').forEach(function (radio) {
      radio.addEventListener("change", function () { byId("sheet-file").disabled = radio.value !== "file"; });
    });
    byId("sheet-import").addEventListener("click", function () {
      var fromFile = main.querySelector('input[name="sheet-source"]:checked').value === "file";
      var file = byId("sheet-file").files[0];
      var loaded = fromFile
        ? file
          ? file.text().then(function (text) { return { text: text, name: file.name }; })
          : Promise.reject(new Error("Choose a CSV file first."))
        : fetch(SAMPLE_SHEET_URL)
          .then(function (res) {
            if (!res.ok) throw new Error("The bundled sample sheet is missing.");
            return res.text();
          })
          .then(function (text) { return { text: text, name: "bundled sample sheet" }; });
      loaded.then(function (sheet) {
        return api("/admin/sizes/import?source_name=" + encodeURIComponent(sheet.name), { method: "POST", raw: sheet.text });
      }).then(function (r) {
        if (!r.ok) return toast(messageOf(r));
        var d = r.data;
        byId("sheet-result").innerHTML =
          '<div class="card cw560 mt12"><p class="eyebrow">Import result</p>' +
          '<p class="serif">' + esc(d.message || "The sheet was imported.") + "</p>" +
          '<table class="table"><tbody>' +
          countRow("Rows in the sheet", d.rows) +
          countRow("Added", d.added) +
          countRow("Updated", d.updated) +
          countRow("Kept: a newer record is already on file", d.kept_newer) +
          countRow("Sizes not kept: no consent", d.sizes_withheld) +
          countRow("Consent withdrawn", (d.consent_withdrawn || []).length) +
          "</tbody></table></div>";
      }).catch(function (error) {
        toast(error.message || "The sheet could not be read.");
      });
    });
  }

  // Employees (People team). Names and sizes: the People team only.
  function pageEmployees(main) {
    if (!isPeople()) return refused(main, "Employees", "the People team");
    return api("/admin/employees").then(function (r) {
      if (!r.ok) return renderInto(main, errorNotice(messageOf(r)));
      var rows = r.data.map(function (e) {
        return "<tr><td>" + esc(e.employee_id) + "</td><td>" + esc(e.name) + "</td><td>" + esc(e.office) + "</td><td>" + esc(e.team) +
          "</td><td>" + esc(e.job_role) + "</td><td>" + esc(e.consent ? "Yes" : "No") + "</td><td>" + esc(e.t_shirt_size || "Not kept") +
          "</td><td>" + esc(e.hoodie_size || "Not kept") + "</td><td>" + esc(fmtDay(e.updated_on)) + "</td></tr>";
      }).join("");
      renderInto(
        main,
        screen(
          "People team only · names and sizes",
          "Employees",
          "Every employee on the sizes sheet and from onboarding. Sizes are shown only where the person agreed to share them.",
          r.data.length
            ? '<table class="table"><thead><tr><th>ID</th><th>Name</th><th>Office</th><th>Team</th><th>Role</th><th>Consent</th><th>T-shirt</th><th>Hoodie</th><th>Last updated</th></tr></thead><tbody>' +
              rows + "</tbody></table>"
            : '<p class="empty">No employees yet. Import the sizes sheet.</p>'
        )
      );
    });
  }

  // Reconciliation (People team). Warehouse updates held for a decision. Approve applies a replaced tracking number
  // and sends its emails; a conflicting event can only be declined.
  function pageReconciliation(main) {
    if (!isPeople()) return refused(main, "Reconciliation", "the People team");
    return api("/admin/reconciliations?status=open").then(function (r) {
      if (!r.ok) return renderInto(main, errorNotice(messageOf(r)));
      var cards = r.data.map(function (item) {
        var replaced = item.kind === "tracking_replaced";
        var approve = replaced ? '<button type="button" class="btn small" data-recon="approve:' + item.id + '">Approve</button>' : "";
        var hint = replaced
          ? "Approving sends the tracking emails to the sender and the recipient. Nothing is sent before you approve."
          : "A conflicting warehouse event is never applied. Decline it to close the item.";
        return '<div class="card"><p class="eyebrow">' + esc(RECON_LABELS[item.kind] || item.kind) + " · " + esc(item.order_ref || "No order") + "</p>" +
          '<p class="serif">' + esc(item.summary) + '</p><p class="small muted">' + esc(hint) + "</p>" +
          '<div class="btn-row">' + approve + '<button type="button" class="btn secondary small" data-recon="decline:' + item.id + '">Decline</button></div></div>';
      }).join("");
      renderInto(
        main,
        screen(
          "People team · warehouse",
          "Reconciliation",
          "Warehouse updates held for a decision. Nothing changes, and nothing is sent, until you decide.",
          r.data.length ? '<div class="stack sm">' + cards + "</div>" : '<p class="empty">No open items.</p>'
        )
      );
      main.querySelectorAll("[data-recon]").forEach(function (b) {
        b.addEventListener("click", function () {
          var parts = b.getAttribute("data-recon").split(":");
          change("/admin/reconciliations/" + parts[1] + "/decide", { decision: parts[0] }, function () {
            toast(parts[0] === "approve" ? "Approved. Demo: the tracking emails are recorded, not sent." : "Declined. Nothing was changed.");
            pageReconciliation(main);
          });
        });
      });
    });
  }

  // Sign-in (mock: the email must be a demo account; the passcode is 000000)
  function pageSignin() {
    var main = byId("main");
    var pending = load("pending");
    function emailStep(error) {
      main.innerHTML =
        '<div class="signin-wrap"><div class="signin-card">' +
        '<img class="logo" src="brand-symbol.svg" alt="Cognition" width="22" height="22">' +
        "<h2>Sign in to the merch store</h2>" +
        '<form id="signin-form" class="form wide" novalidate>' +
        field("si-email", "Work email", "", "email", ' autocomplete="username" placeholder="you@company.com"') +
        '<p class="small muted" role="alert" id="si-error">' + esc(error || "") + "</p>" +
        '<button class="btn" type="submit">Log in</button></form>' +
        '<p class="small muted">Demo accounts. Pick a role to fill in its email:</p>' +
        '<div class="role-row">' +
        '<button type="button" class="btn secondary" data-demo="people@example.com">People team</button>' +
        '<button type="button" class="btn secondary" data-demo="manager@example.com">Team manager</button>' +
        '<button type="button" class="btn secondary" data-demo="member@example.com">Employee</button></div>' +
        '<p class="small muted">Demo only. Sign-in is a mock: the second step checks the passcode shown on the next page.</p></div></div>';
      main.querySelectorAll("[data-demo]").forEach(function (b) {
        b.addEventListener("click", function () { byId("si-email").value = b.getAttribute("data-demo"); });
      });
      byId("signin-form").addEventListener("submit", function (e) {
        e.preventDefault();
        var email = byId("si-email").value.trim().toLowerCase();
        if (email.indexOf("@") < 0) return (byId("si-error").textContent = "Enter your email.");
        fetch("/api/me", { headers: { "X-User-Email": email } }).then(function (res) {
          if (!res.ok) return (byId("si-error").textContent = "That is not a demo account. Try member@example.com, manager@example.com or people@example.com.");
          return res.json().then(function (me) {
            store("pending", { email: email, name: me.name });
            codeStep(email, me.name);
          });
        }).catch(function () {
          byId("si-error").textContent = "The store is not reachable right now.";
        });
      });
    }
    function codeStep(email, name) {
      main.innerHTML =
        '<div class="signin-wrap"><div class="signin-card">' +
        '<img class="logo" src="brand-symbol.svg" alt="Cognition" width="22" height="22">' +
        "<h2>Verification Page</h2>" +
        '<p class="passcode">The passcode is 000000</p>' +
        '<p class="serif">Enter the passcode to continue as ' + esc(name) + ".</p>" +
        '<form id="code-form" class="form wide" novalidate>' +
        field("si-code", "Six-digit code", "", "text", ' inputmode="numeric" autocomplete="one-time-code" maxlength="6" pattern="[0-9]{6}"') +
        '<p class="small muted" role="alert" id="code-error"></p>' +
        '<button class="btn" type="submit">Verify and continue</button></form>' +
        '<p class="small muted"><button type="button" class="chip" id="code-back">Use another email</button></p>' +
        '<p class="small muted">Demo only: the passcode is 000000.</p></div></div>';
      byId("code-back").addEventListener("click", function () { forget("pending"); emailStep(""); });
      byId("code-form").addEventListener("submit", function (e) {
        e.preventDefault();
        var code = byId("si-code").value.trim();
        if (code !== "000000") return (byId("code-error").textContent = "That passcode is not right. It is 000000.");
        setEmail(email);
        forget("pending");
        var back = load("return");
        forget("return");
        location.href = back || "index.html";
      });
    }
    if (pending && pending.email) codeStep(pending.email, pending.name);
    else emailStep("");
  }

  // ---- approval link (from a flag message) ----------------------------------------------------
  // approve.html?flag=<id>&token=<token>. Shows the flag's event context (never the recipient's address), then
  // Approve this order, which asks for a confirmation first. The server checks the token, the person and the flag.

  function approvalFrame(main, body) {
    renderInto(main, '<div class="stack">' + header("Approve an order", "Approve an order", "") + body + "</div>");
  }

  function pageApprove(main) {
    var params = new URLSearchParams(location.search);
    var flagId = params.get("flag");
    var token = params.get("token");
    if (!flagId || !token) {
      return approvalFrame(main, errorNotice("This link is incomplete. Open the link in the flag message again."));
    }
    return loadApproval(main, flagId, token, "");
  }

  function loadApproval(main, flagId, token, notice) {
    return api("/flags/" + encodeURIComponent(flagId) + "/approval?token=" + encodeURIComponent(token)).then(function (r) {
      if (!r.ok) return approvalFrame(main, errorNotice(messageOf(r)));
      drawApproval(main, flagId, token, r.data, notice);
    });
  }

  function drawApproval(main, flagId, token, view, notice) {
    var ev = view.event || {};
    var over = Object.keys(view.breaches || {}).map(function (name) { return name + " × " + view.breaches[name]; }).join(", ");
    var facts = [
      ["Order", view.order_ref],
      ["Ordering team", ev.ordering_team || "Not given"],
      ["Purpose", ev.purpose || "Not given"],
      ["Needed by", fmtDay(ev.date_needed)],
      ["Headcount", ev.headcount === null || ev.headcount === undefined ? "Not given" : ev.headcount],
      ["City", ev.city || "Not given"],
      ["Location type", LOCATION_LABELS[ev.location_type] || ev.location_type || "Not given"],
      ["Over the threshold", over + " (threshold " + view.threshold + ")"],
      ["Items in the order", view.order_quantity]
    ];
    var table = '<table class="table"><tbody>' +
      facts.map(function (f) { return "<tr><td>" + esc(f[0]) + "</td><td>" + esc(f[1]) + "</td></tr>"; }).join("") +
      "</tbody></table>";

    var decision;
    if (view.status === "approved") {
      decision = '<div class="notice"><span class="eyebrow">Approved</span>Approved by ' + esc(view.decided_by || "someone") +
        " on " + esc(fmtTime(view.decided_at)) + ". Nothing else is needed.</div>";
    } else if (view.status === "declined") {
      decision = '<div class="notice warn" role="alert"><span class="eyebrow">Declined</span>This order was declined, so it cannot be approved.</div>';
    } else {
      decision = '<div class="btn-row"><button type="button" class="btn" id="approve-open">Approve this order</button></div>';
    }

    approvalFrame(main,
      (notice ? '<div class="notice"><span class="eyebrow">Result</span>' + esc(notice) + "</div>" : "") +
      '<div class="card"><p class="eyebrow">Event context</p>' + table + "</div>" +
      decision +
      '<p class="small muted">The recipient\'s address is not shown here. The People team holds it.</p>' +
      '<div class="btn-row"><a class="btn secondary" href="index.html">Back to Home</a></div>');

    var open = byId("approve-open");
    if (open) {
      open.addEventListener("click", function () {
        popup("Approve order " + view.order_ref + "?", "Confirm approval",
          '<p class="serif">You are approving order ' + esc(view.order_ref) + ": " + esc(view.order_quantity) +
          " items in total (" + esc(over) + ", over the threshold of " + esc(view.threshold) + ").</p>" +
          '<p class="note">Approved once. The approval is recorded with your name and the time.</p>',
          [
            {
              label: "Confirm approval",
              onClick: function (scrim, close) {
                api("/flags/" + encodeURIComponent(flagId) + "/approve-by-link", { method: "POST", body: { token: token } }).then(function (r) {
                  close();
                  if (!r.ok) {
                    toast(messageOf(r));
                    return loadApproval(main, flagId, token, "");
                  }
                  var done = r.data;
                  return loadApproval(main, flagId, token,
                    "Approved. Order " + view.order_ref + " is placed. Approved by " + (done.decided_by || "you") +
                    " on " + fmtTime(done.decided_at) + ".");
                });
              }
            },
            { label: "Cancel", secondary: true }
          ]);
      });
    }
  }

  // ---- routing ---------------------------------------------------------------------------------

  var PAGES = {
    home: pageHome,
    collection: pageCollection,
    gifting: pageGifting,
    product: pageProduct,
    orders: pageOrders,
    "order-history": pageOrderHistory,
    cart: pageCart,
    details: pageDetails,
    recipient: pageRecipient,
    date: pageDate,
    placed: function (main) { return pageOrderView(main, true); },
    order: function (main) { return pageOrderView(main, false); },
    help: pageHelp,
    admin: pageAdmin,
    "my-sizes": pageMySizes,
    team: pageTeam,
    "people-onboarding": pageOnboarding,
    "people-starter-kits": pageStarterKits,
    "people-tasks": pageTasks,
    "people-sizes-import": pageSizesImport,
    "people-employees": pageEmployees,
    "people-reconciliation": pageReconciliation,
    approve: pageApprove
  };

  function start() {
    var page = document.body.getAttribute("data-page");
    document.body.classList.add("v3");
    if (page === "signin") return pageSignin();

    if (!getEmail()) return signInThen(page);
    buildShell();
    var main = byId("main");
    main.innerHTML = '<p class="empty">Loading…</p>';

    api("/me").then(function (r) {
      if (!r.ok) {
        clearEmail();
        return signInThen(page);
      }
      state.me = r.data;
      decorateShell();
      if (document.body.getAttribute("data-help") === "open") setHelp(true);
      refreshCart();
      var run = PAGES[page];
      if (!run) return renderInto(main, errorNotice("This page is not part of the demo."));
      return loadCatalogueSafely().then(function (cat) {
        fillFeatured(cat);
        return run(main);
      });
    }).catch(function (error) {
      renderInto(main, errorNotice(error && error.message ? error.message : "Something went wrong."));
    });
  }

  // A page that needs a sign-in first (the approval link) comes back to itself once the person has signed in.
  function signInThen(page) {
    if (page === "approve") store("return", location.href);
    return (location.href = "signin.html");
  }

  function loadCatalogueSafely() {
    return loadCatalogue().catch(function () { return null; });
  }

  document.addEventListener("DOMContentLoaded", start);
})();
