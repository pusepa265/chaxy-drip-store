const CURRENCY = document.body.dataset.currency || "MWK";
let isAdmin = document.body.dataset.isAdmin === "1";
let activeCategory = "ALL";
let products = [];
let cart = [];

const fmt = (val) => `${CURRENCY} ${Number(val || 0).toLocaleString(undefined, { maximumFractionDigits: 2 })}`;

// Initial view from /admin route
const initialView = document.body.dataset.initialView || (window.location.pathname === "/admin" ? "admin" : "customer");
if (initialView === "admin") {
  document.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
  document.getElementById("customerView").classList.add("hidden");
  document.getElementById("adminView").classList.remove("hidden");
  if (typeof syncAdminView === "function") {
    syncAdminView();
  }
}

// Navigation tabs
document.querySelectorAll(".tab-btn").forEach((btn) => {
  btn.addEventListener("click", async () => {
    document.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    const view = btn.dataset.view;
    document.getElementById("customerView").classList.toggle("hidden", view !== "customer");
    document.getElementById("adminView").classList.toggle("hidden", view !== "admin");
    if (view === "customer") {
      await loadProducts();
    } else {
      await syncAdminView();
    }
  });
});

// Category pills
document.getElementById("categoryBar").addEventListener("click", async (e) => {
  const pill = e.target.closest(".cat-pill");
  if (!pill) return;
  document.querySelectorAll(".cat-pill").forEach((p) => p.classList.remove("active"));
  pill.classList.add("active");
  activeCategory = pill.dataset.category;
  await loadProducts();
});

async function loadProducts() {
  const url = `/api/products?category=${encodeURIComponent(activeCategory)}`;
  const res = await fetch(url);
  products = await res.json();
  renderProducts();
}

function renderProducts() {
  const grid = document.getElementById("productGrid");
  if (!products.length) {
    grid.innerHTML = `<p>No products in ${activeCategory} yet.</p>`;
    return;
  }
  grid.innerHTML = products
    .map(
      (p) => `
      <article class="product-card">
        <img src="${p.image_url}" alt="${p.name}" />
        <span class="badge">${p.category}</span>
        <h3>${p.name}</h3>
        <p style="color:var(--muted);font-size:0.88rem;">${p.description || ""}</p>
        <div class="price-row">
          <strong>${fmt(p.price)}</strong>
          <small style="color:var(--muted);">Stock: ${p.stock}</small>
        </div>
        <button class="btn-primary" style="width:100%;" ${p.stock <= 0 ? "disabled" : ""} onclick="addToCart(${p.id})">
          ${p.stock > 0 ? "Add to Cart" : "Out of Stock"}
        </button>
      </article>
    `
    )
    .join("");
}

function addToCart(productId) {
  const prod = products.find((p) => p.id === productId);
  if (!prod || prod.stock <= 0) return;

  const existing = cart.find((i) => i.product_id === productId);
  if (existing) {
    if (existing.quantity >= prod.stock) return;
    existing.quantity += 1;
  } else {
    cart.push({ product_id: prod.id, name: prod.name, price: prod.price, quantity: 1 });
  }
  renderCart();
}

function renderCart() {
  const count = cart.reduce((sum, i) => sum + i.quantity, 0);
  const total = cart.reduce((sum, i) => sum + i.price * i.quantity, 0);
  document.getElementById("cartCount").textContent = count;
  document.getElementById("cartTotal").textContent = fmt(total);

  const box = document.getElementById("cartItems");
  if (!cart.length) {
    box.innerHTML = `<p style="color:var(--muted);">Cart is empty.</p>`;
    return;
  }
  box.innerHTML = cart
    .map(
      (item, idx) => `
      <div class="cart-item">
        <div>
          <strong>${item.name}</strong><br />
          <small>${item.quantity} × ${fmt(item.price)}</small>
        </div>
        <button onclick="removeCartItem(${idx})">Remove</button>
      </div>
    `
    )
    .join("");
}

function removeCartItem(idx) {
  cart.splice(idx, 1);
  renderCart();
}

document.getElementById("openCartBtn").addEventListener("click", () => {
  document.getElementById("cartDrawer").classList.remove("hidden");
});
document.getElementById("closeCartBtn").addEventListener("click", () => {
  document.getElementById("cartDrawer").classList.add("hidden");
});

document.getElementById("checkoutForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const msg = document.getElementById("checkoutMessage");
  msg.textContent = "";

  const formData = new FormData(e.target);
  const payload = {
    customer_name: formData.get("customer_name"),
    customer_phone: formData.get("customer_phone"),
    customer_email: formData.get("customer_email"),
    delivery_address: formData.get("delivery_address"),
      payment_method: formData.get("payment_method"),
    items: cart.map((i) => ({ product_id: i.product_id, quantity: i.quantity })),
  };

  const res = await fetch("/api/purchases", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const data = await res.json();
  if (!res.ok) {
    msg.style.color = "#f87171";
    msg.textContent = data.error || "Checkout failed.";
    return;
  }

  cart = [];
  renderCart();
  e.target.reset();
  msg.style.color = "#4ade80";
  const box = document.getElementById("paymentRedirectBox");
    const logoSrc = data.payment_method === "TNM_MPAMBA" ? "/static/images/payments/tnm-mpamba.png" : "/static/images/payments/airtel-money.webp";
    msg.textContent = `Order #${data.purchase_ids.join(", ")} created. Complete payment via ${label}.`;
    if (data.payment_url) { window.location.assign(data.payment_url); return; }
    if (box) {
      box.innerHTML = `<div style="display:flex;align-items:center;gap:8px;margin-bottom:6px;"><img src="${logoSrc}" alt="${label}" style="height:24px;width:auto;object-fit:contain;"><strong>${label}</strong></div><p id="paymentInstructions">Pay via ${label} for Order #${data.purchase_ids.join(", ")} and share your transaction ID with admin to confirm.</p><a id="paymentRedirectLink" class="btn-primary hidden" target="_blank" rel="noopener">Proceed to Payment</a>`;
      box.classList.remove("hidden");
    }
  if (isAdmin) await loadAdminSummary();
});
const paymentSelect = document.getElementById("paymentMethod");
const paymentButtons = document.querySelectorAll(".payment-option");
paymentButtons.forEach((btn) => {
  btn.addEventListener("click", () => {
    const method = btn.dataset.method;
    if (paymentSelect) paymentSelect.value = method;
    paymentButtons.forEach((b) => { b.style.borderColor = b === btn ? "#f59e0b" : "#444"; });
  });
});

// Admin auth & dashboard
async function loadCaptcha() {
  const display = document.getElementById("captchaDisplay");
  if (!display) return;
  const res = await fetch("/api/admin/captcha", { cache: "no-store" });
  const data = await res.json();
  display.textContent = data.captcha || "------";
  const input = document.getElementById("adminCaptcha");
  if (input) input.value = "";
}

document.getElementById("refreshCaptchaBtn").addEventListener("click", loadCaptcha);

async function syncAdminView() {
  const res = await fetch("/api/admin/status");
  const st = await res.json();
  isAdmin = Boolean(st.is_admin);
  const adminTab = document.getElementById("adminTabBtn"); if (adminTab) adminTab.classList.toggle("hidden", !isAdmin);
  document.getElementById("adminLoginBox").classList.toggle("hidden", isAdmin);
  document.getElementById("adminDashboard").classList.toggle("hidden", !isAdmin);
  if (isAdmin) {
    await loadProducts();
    await loadAdminSummary();
  } else {
    await loadCaptcha();
  }
}

document.getElementById("adminLoginForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const username = document.getElementById("adminUsername").value;
  const password = document.getElementById("adminPassword").value;
  const captcha = document.getElementById("adminCaptcha").value;

  const res = await fetch("/api/admin/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username, password, captcha }),
  });
  const data = await res.json();
  if (!res.ok) {
    document.getElementById("loginError").textContent = data.error || "Login failed.";
    await loadCaptcha();
    return;
  }
  document.getElementById("loginError").textContent = "";
  e.target.reset();
  await syncAdminView();
});

document.getElementById("adminLogoutBtn").addEventListener("click", async () => {
  await fetch("/api/admin/logout", { method: "POST" });
  await syncAdminView();
});

document.getElementById("uploadProductForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const msg = document.getElementById("uploadMessage");
  const fd = new FormData(e.target);

  const res = await fetch("/api/products", { method: "POST", body: fd });
  const data = await res.json();
  if (!res.ok) {
    msg.style.color = "#f87171";
    msg.textContent = data.error || "Upload failed.";
    return;
  }
  msg.style.color = "#4ade80";
  msg.textContent = `Uploaded "${data.name}" to ${data.category}. It is now live in the Customer Store.`;
  e.target.reset();
  await loadProducts();
  await loadAdminSummary();
});

async function loadAdminSummary() {
 const res = await fetch(`/api/admin/summary?_=${Date.now()}`, { cache: "no-store" });
  if (!res.ok) return;
  const s = await res.json();

  document.getElementById("statRevenue").textContent = fmt(s.total_revenue);
  document.getElementById("statSold").textContent = s.total_units_sold;
  document.getElementById("statStock").textContent = s.total_stock_units;
  document.getElementById("statOrders").textContent = s.total_orders;

  document.getElementById("categorySummaryBody").innerHTML = s.category_breakdown
    .map(
      (c) => `
      <tr>
        <td>${c.category}</td>
        <td>${c.available_stock}</td>
        <td>${c.sold_units}</td>
        <td>${fmt(c.revenue)}</td>
      </tr>
    `
    )
    .join("");

  const allRes = await fetch(`/api/products?category=ALL&_=${Date.now()}`, { cache: "no-store" });
  const allProducts = await allRes.json();
  document.getElementById("adminProductsBody").innerHTML = allProducts
    .map(
      (p) => `
      <tr>
        <td>${p.name}</td>
        <td>${p.category}</td>
        <td>${fmt(p.price)}</td>
        <td>${p.sold_count}</td>
        <td>${p.stock}</td>
        <td>
          <input type="number" min="0" class="stock-input" id="stock-${p.id}" value="${p.stock}" />
          <button onclick="saveStock(${p.id})">Save</button>
        </td>
      </tr>
    `
    )
    .join("");

  document.getElementById("purchasesBody").innerHTML = s.purchases
    .map(
      (pu) => `
      <tr>
        <td>${pu.id}</td>
        <td>${pu.customer_name}</td>
        <td>${pu.customer_phone}</td>
        <td>${pu.product_name}</td>
        <td>${pu.category}</td>
        <td>${pu.quantity}</td>
        <td>${fmt(pu.total_price)}</td>
        <td>${pu.delivery_address}</td>
        <td>${pu.purchased_at}</td>
      </tr>
    `
    )
    .join("");
}

async function saveStock(productId) {
  const input = document.getElementById(`stock-${productId}`);
  const stock = Number(input.value);
  const res = await fetch(`/api/products/${productId}/stock`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ stock }),
  });
  if (res.ok) {
    await loadProducts();
    await loadAdminSummary();
  }
}

renderCart();
loadProducts();

document.getElementById("deleteAllProductsBtn")?.addEventListener("click", async () => {
  if (!window.confirm("Delete ALL products from inventory? This cannot be undone.")) return;
   const typed = window.prompt("Type DELETE to confirm wiping the catalog:");
  if (!typed || typed.trim().toUpperCase() !== "DELETE") return;

  const res = await fetch("/api/admin/products/delete-all", { method: "POST" });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    alert(data.error || "Failed to delete products.");
    return;
  }

  alert(`Deleted ${data.deleted ?? 0} products.`);
  if (typeof syncAdminView === "function") await syncAdminView();
  if (typeof loadAdminSummary === "function") await loadAdminSummary();
  if (typeof loadProducts === "function") await loadProducts();
});

(function () {
  function setDrawerOpen(open) {
    var d = document.getElementById("cartDrawer");
    if (!d) return;
    if (open) {
      d.hidden = false;
      d.classList.remove("hidden");
      d.classList.add("open");
      d.setAttribute("aria-hidden", "false");
      d.style.transform = "translateX(0)";
    } else {
      d.classList.remove("open");
      d.setAttribute("aria-hidden", "true");
            d.style.transform = "translateX(calc(100% + 28px))";

    }
  }
  document.addEventListener("click", function (e) {
    if (e.target.closest("#openCartBtn,[data-open-cart]")) {
      setDrawerOpen(true);
    } else if (e.target.closest("#closeCartBtn,[data-close-cart]")) {
      e.preventDefault();
      setDrawerOpen(false);
    }
  });
})();

function syncFlagImage(select) {
  if (!select) return;
  var wrap = select.closest(".phone-select-wrap") || select.parentElement;
  var img = wrap ? wrap.querySelector(".phone-flag-img") : null;
  var opt = select.options[select.selectedIndex];
  var iso = (opt && opt.dataset && opt.dataset.iso) || "mw";
  if (img) {
    img.src = "https://flagcdn.com/w20/" + iso + ".png";
    img.alt = iso.toUpperCase() + " flag";
  }
}

document.addEventListener("change", function (e) {
  if (e.target && e.target.classList.contains("country-code-select")) {
    syncFlagImage(e.target);
  }
});

document.addEventListener("DOMContentLoaded", function () {
  document.querySelectorAll(".country-code-select").forEach(syncFlagImage);
});


(function () {
  const bar = document.getElementById("categoryBar");
  const toggle = document.getElementById("categoryToggleBtn");
  const menu = document.getElementById("categoryMenu");
  if (!bar || !toggle || !menu) return;

  function setMenuOpen(open) {
    menu.classList.toggle("open", open);
    toggle.setAttribute("aria-expanded", String(open));
  }

  toggle.addEventListener("click", (e) => {
    e.stopPropagation();
    setMenuOpen(!menu.classList.contains("open"));
  });

  menu.addEventListener("click", (e) => {
    const pill = e.target.closest(".cat-pill");
    if (!pill) return;
    const cat = pill.dataset.category || "ALL";
    menu.querySelectorAll(".cat-pill").forEach((p) => p.classList.toggle("active", p === pill));
    toggle.innerHTML = `Categories: ${cat} &#9662;`;
    setMenuOpen(false);
  });

  document.addEventListener("click", (e) => {
    if (!e.target.closest("#categoryBar")) setMenuOpen(false);
  });
})();
