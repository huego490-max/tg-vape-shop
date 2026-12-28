const tg = window.Telegram ? window.Telegram.WebApp : null;
if (tg) {
  tg.ready();
  tg.expand();
}

const state = {
  categories: [],
  products: [],
  allBrands: [],
  selectedCategory: "all",
  selectedBrand: "",
  search: "",
  inStockOnly: true,
  selectedFlavors: {},
  cart: JSON.parse(localStorage.getItem("tg_shop_cart_v2") || "{}"),
  deliveryMethod: "pickup",
  paymentMethod: "card",
};

function haptic(type = "light") {
  try {
    tg?.HapticFeedback?.impactOccurred(type);
  } catch (_) {}
}

function showToast(msg) {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.classList.remove("hidden");
  setTimeout(() => el.classList.add("hidden"), 2400);
}

function apiHeaders() {
  const headers = { "Content-Type": "application/json" };
  const initData = window.Telegram?.WebApp?.initData;
  if (initData) {
    headers["X-Telegram-Init-Data"] = initData;
  }
  return headers;
}

function saveCart() {
  localStorage.setItem("tg_shop_cart_v2", JSON.stringify(state.cart));
  renderCartBar(true);
}

function getFlavors(product) {
  return (product.flavor || "Классический")
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean);
}

function getSelectedFlavor(product) {
  const list = getFlavors(product);
  return state.selectedFlavors[product.id] || list[0] || "Классический";
}

function cartKey(productId, flavor) {
  return `${productId}::${flavor}`;
}

function getProductTotalQtyInCart(productId) {
  return Object.values(state.cart)
    .filter((entry) => entry && entry.productId === productId)
    .reduce((sum, entry) => sum + entry.quantity, 0);
}

function getCartItems() {
  const items = [];
  for (const [key, entry] of Object.entries(state.cart)) {
    if (!entry || !entry.quantity) continue;
    const prod = state.products.find((p) => p.id === entry.productId);
    if (prod && entry.quantity > 0) {
      items.push({ key, product: prod, flavor: entry.flavor, quantity: Math.min(entry.quantity, prod.stock) });
    }
  }
  return items;
}

window.jumpToCategory = function (slug) {
  state.selectedCategory = slug;
  state.selectedBrand = "";
  haptic("light");
  loadCatalog();
  document.getElementById("productGrid")?.scrollIntoView({ behavior: "smooth", block: "start" });
};

window.selectFlavor = function (productId, flavor) {
  state.selectedFlavors[productId] = flavor;
  haptic("light");
  renderProducts();
};

function changeQty(productId, delta, explicitFlavor = null) {
  const prod = state.products.find((p) => p.id === productId);
  if (!prod) return;
  const flavor = explicitFlavor || getSelectedFlavor(prod);
  const key = cartKey(productId, flavor);
  const current = state.cart[key]?.quantity || 0;
  const totalForProd = getProductTotalQtyInCart(productId);
  const next = current + delta;

  if (next <= 0) {
    delete state.cart[key];
  } else if (delta > 0 && totalForProd + delta > prod.stock) {
    showToast(`В наличии только ${prod.stock} шт.`);
    return;
  } else {
    state.cart[key] = { productId, flavor, quantity: next };
  }
  haptic("light");
  saveCart();
  renderProducts();
}

async function loadCatalog() {
  const params = new URLSearchParams();
  if (state.selectedCategory !== "all") params.set("category", state.selectedCategory);
  if (state.selectedBrand) params.set("brand", state.selectedBrand);
  if (state.search) params.set("search", state.search);
  if (state.inStockOnly) params.set("in_stock", "true");

  const res = await fetch(`/api/catalog?${params.toString()}`);
  const data = await res.json();
  state.categories = data.categories || [];
  state.products = data.products || [];
  if (!state.selectedBrand) {
    state.allBrands = data.filters?.brands || [];
  }
  renderTabs();
  renderBrands();
  renderProducts();
  renderCartBar();
}

function renderTabs() {
  const el = document.getElementById("categoryTabs");
  const tabs = [{ slug: "all", name: "Все" }, ...state.categories];
  el.innerHTML = tabs
    .map(
      (c) =>
        `<button class="tab-btn ${state.selectedCategory === c.slug ? "active" : ""}" data-cat="${c.slug}">${c.name}</button>`
    )
    .join("");

  el.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.onclick = () => {
      state.selectedCategory = btn.dataset.cat;
      state.selectedBrand = "";
      haptic("light");
      loadCatalog();
    };
  });
}

function renderBrands() {
  const el = document.getElementById("brandPills");
  const brands = ["", ...state.allBrands];
  el.innerHTML = brands
    .map(
      (b) =>
        `<button class="pill-btn ${state.selectedBrand === b ? "active" : ""}" data-brand="${b}">${b || "Все бренды"}</button>`
    )
    .join("");

  el.querySelectorAll(".pill-btn").forEach((btn) => {
    btn.onclick = () => {
      state.selectedBrand = btn.dataset.brand;
      haptic("light");
      loadCatalog();
    };
  });
}

function categoryEmoji(slug) {
  if (slug === "snus") return "🧊";
  if (slug === "disposables") return "💨";
  return "💧";
}

function renderCardHtml(p) {
  const flavors = getFlavors(p);
  const activeFlavor = getSelectedFlavor(p);
  const key = cartKey(p.id, activeFlavor);
  const qty = state.cart[key]?.quantity || 0;
  const out = p.stock <= 0;
  const specs = [
    p.strength ? `<span class="badge badge-accent">${p.strength}</span>` : "",
    p.puffs ? `<span class="badge">${p.puffs} тяг</span>` : "",
  ].join("");

  const isPhoto = p.image_url && !p.image_url.endsWith(".svg");
  const visual = p.image_url
    ? `<img src="${p.image_url}" alt="${p.name}" />`
    : `<span class="card-brand">${p.brand}</span><span class="card-emoji">${categoryEmoji(p.category_slug)}</span>`;

  const flavorSliderHtml = `
    <div class="flavor-slider" onclick="event.stopPropagation()">
      ${flavors
        .map(
          (f) =>
            `<button type="button" class="flavor-chip ${f === activeFlavor ? "active" : ""}" onclick="selectFlavor(${p.id}, '${f.replace(/'/g, "\\'")}')">${f}</button>`
        )
        .join("")}
    </div>`;

  const actionHtml = out
    ? `<button class="add-btn" disabled>Нет</button>`
    : qty > 0
    ? `<div class="stepper" onclick="event.stopPropagation()">
         <button onclick="changeQty(${p.id}, -1)">−</button>
         <span>${qty}</span>
         <button onclick="changeQty(${p.id}, 1)">+</button>
       </div>`
    : `<button class="add-btn" onclick="event.stopPropagation(); changeQty(${p.id}, 1)">+ В корз.</button>`;

  return `
    <div class="card" id="card-${p.id}" onclick="openProduct(${p.id})">
      <div class="card-visual ${isPhoto ? "card-visual-photo" : ""}">${visual}</div>
      <div class="card-main">
        <div>
          <div style="display:flex;align-items:center;justify-content:space-between;gap:6px">
            <span class="card-brand">${p.brand}</span>
            <div class="card-badges">${specs}</div>
          </div>
          <div class="card-title" style="margin-top:3px">${p.name}</div>
          ${flavorSliderHtml}
        </div>
        <div class="card-footer">
          <span class="card-price">${p.price} ₽</span>
          ${actionHtml}
        </div>
      </div>
    </div>
  `;
}

function renderProducts() {
  const grid = document.getElementById("productGrid");
  if (!state.products.length) {
    grid.innerHTML = `
      <div class="empty-state">
        <p>Ничего не найдено.</p>
        <button class="primary-btn" onclick="openRequestModal('${(state.search || "").replace(/'/g, "\\'")}')">
          ✨ Заказать нужную модель и вкус
        </button>
      </div>`;
    return;
  }

  let feedHtml = "";
  if (state.selectedCategory === "all" && !state.search && !state.selectedBrand) {
    for (const cat of state.categories) {
      const catItems = state.products.filter((p) => p.category_slug === cat.slug);
      if (!catItems.length) continue;
      const emoji = cat.slug === "snus" ? "🧊" : "💨";
      feedHtml += `<div class="section-heading"><span>${emoji} ${cat.name}</span><span class="section-count">${catItems.length} поз.</span></div>`;
      feedHtml += catItems.map(renderCardHtml).join("");
    }
  } else {
    feedHtml = state.products.map(renderCardHtml).join("");
  }

  grid.innerHTML =
    feedHtml +
    `<div class="request-banner">
       <p>Не нашли нужную модель или вкус? Напишите нам, и мы привезём под заказ!</p>
       <button class="icon-btn icon-btn-accent" onclick="openRequestModal()">✨ Оставить заявку на товар</button>
     </div>`;
}

function renderCartBar(animate = false) {
  const bar = document.getElementById("cartBar");
  const items = getCartItems();
  const count = items.reduce((s, i) => s + i.quantity, 0);
  const total = items.reduce((s, i) => s + i.quantity * i.product.price, 0);

  if (count === 0) {
    bar.classList.add("hidden");
    return;
  }
  bar.classList.remove("hidden");
  document.getElementById("cartCountLabel").textContent = `${count} шт. в корзине`;
  document.getElementById("cartTotalLabel").textContent = `${total} ₽`;
  if (animate) {
    bar.classList.remove("bump");
    void bar.offsetWidth;
    bar.classList.add("bump");
  }
}

function openModal(id) {
  document.getElementById(id).classList.remove("hidden");
}

function closeModal(id) {
  document.getElementById(id).classList.add("hidden");
}

window.openProduct = function (pid) {
  const p = state.products.find((x) => x.id === pid);
  if (!p) return;
  const flavors = getFlavors(p);
  const activeFlavor = getSelectedFlavor(p);
  const body = document.getElementById("productModalBody");
  body.innerHTML = `
    <div class="card-brand">${p.brand} · ${p.category_name}</div>
    <h2 style="margin:6px 0 6px">${p.name}</h2>
    <div class="card-badges" style="margin-bottom:10px">
      ${p.strength ? `<span class="badge badge-accent">Крепость: ${p.strength}</span>` : ""}
      ${p.puffs ? `<span class="badge">${p.puffs} затяжек</span>` : ""}
      <span class="badge">В наличии: ${p.stock} шт.</span>
    </div>
    <p style="font-size:13px;line-height:1.45;color:var(--muted);margin-bottom:10px">${p.description || "Оригинальная продукция."}</p>
    <div class="form-group">
      <label>Выберите вкус (листайте ползунок):</label>
      <div class="flavor-slider" id="modalFlavorSlider">
        ${flavors
          .map(
            (f) =>
              `<button type="button" class="flavor-chip ${f === activeFlavor ? "active" : ""}" onclick="selectModalFlavor(${p.id}, '${f.replace(/'/g, "\\'")}', this)">${f}</button>`
          )
          .join("")}
      </div>
    </div>
    <div class="form-group">
      <label>Или введите свой вкус (если нет в списке):</label>
      <input id="customFlavorInput" type="text" placeholder="Например: Кола-лайм" />
    </div>
    <div style="display:flex;align-items:center;justify-content:space-between;margin-top:16px">
      <strong style="font-size:20px">${p.price} ₽</strong>
      <button class="primary-btn" onclick="addFromModal(${p.id})" ${p.stock <= 0 ? "disabled" : ""}>
        Добавить в корзину
      </button>
    </div>
  `;
  openModal("productModal");
};

window.selectModalFlavor = function (pid, flavor, btn) {
  state.selectedFlavors[pid] = flavor;
  document.querySelectorAll("#modalFlavorSlider .flavor-chip").forEach((b) => b.classList.remove("active"));
  btn.classList.add("active");
  document.getElementById("customFlavorInput").value = "";
  renderProducts();
};

window.addFromModal = function (pid) {
  const custom = document.getElementById("customFlavorInput")?.value?.trim();
  const prod = state.products.find((x) => x.id === pid);
  if (!prod) return;
  const chosen = custom || getSelectedFlavor(prod);
  changeQty(pid, 1, chosen);
  closeModal("productModal");
  showToast(`Добавлено: ${prod.name} (${chosen})`);
};

function renderCartModal() {
  const body = document.getElementById("cartModalBody");
  const items = getCartItems();
  if (!items.length) {
    body.innerHTML = `<div class="empty-state">Корзина пуста</div>`;
    return;
  }

  const total = items.reduce((s, i) => s + i.quantity * i.product.price, 0);
  const itemsHtml = items
    .map(
      ({ product: p, flavor, quantity: q }) => `
      <div class="cart-item">
        <div class="cart-item-info">
          <div class="cart-item-title">${p.name}</div>
          <div class="cart-item-sub">${flavor} · ${p.price} ₽/шт</div>
        </div>
        <div class="stepper">
          <button onclick="changeQty(${p.id}, -1, '${flavor.replace(/'/g, "\\'")}'); renderCartModal()">−</button>
          <span>${q}</span>
          <button onclick="changeQty(${p.id}, 1, '${flavor.replace(/'/g, "\\'")}'); renderCartModal()">+</button>
        </div>
      </div>`
    )
    .join("");

  body.innerHTML = `
    ${itemsHtml}
    <div class="form-group">
      <label>Способ получения</label>
      <div class="seg-group">
        <button type="button" class="seg-btn ${state.deliveryMethod === "pickup" ? "active" : ""}" onclick="setDelivery('pickup')">Самовывоз</button>
        <button type="button" class="seg-btn ${state.deliveryMethod === "courier" ? "active" : ""}" onclick="setDelivery('courier')">Курьером</button>
      </div>
    </div>
    <div class="form-group ${state.deliveryMethod === "pickup" ? "hidden" : ""}" id="addressGroup">
      <label>Адрес доставки *</label>
      <input id="addressInput" type="text" placeholder="Улица, дом, подъезд, квартира" />
    </div>
    <div class="form-group">
      <label>Телефон для связи</label>
      <input id="phoneInput" type="tel" placeholder="+7 999 000-00-00" />
    </div>
    <div class="form-group">
      <label>Комментарий к заказу</label>
      <input id="commentInput" type="text" placeholder="Удобное время, пожелания..." />
    </div>
    <div class="form-group">
      <label>Способ оплаты</label>
      <div class="seg-group">
        <button type="button" class="seg-btn ${state.paymentMethod === "card" ? "active" : ""}" onclick="setPayment('card')">Перевод на карту</button>
        <button type="button" class="seg-btn ${state.paymentMethod === "sbp" ? "active" : ""}" onclick="setPayment('sbp')">СБП по номеру</button>
      </div>
    </div>
    <button id="submitOrderBtn" class="primary-btn full-btn" onclick="submitOrder()">
      Оформить заказ на ${total} ₽
    </button>
  `;
}

window.setDelivery = function (m) {
  state.deliveryMethod = m;
  renderCartModal();
};

window.setPayment = function (m) {
  state.paymentMethod = m;
  renderCartModal();
};

window.submitOrder = async function () {
  const items = getCartItems();
  if (!items.length) return;

  const address = document.getElementById("addressInput")?.value?.trim() || "";
  const phone = document.getElementById("phoneInput")?.value?.trim() || "";
  const comment = document.getElementById("commentInput")?.value?.trim() || "";

  if (state.deliveryMethod === "courier" && !address) {
    showToast("Укажите адрес доставки");
    return;
  }

  const btn = document.getElementById("submitOrderBtn");
  btn.disabled = true;
  btn.textContent = "Оформляем...";

  try {
    const res = await fetch("/api/orders", {
      method: "POST",
      headers: apiHeaders(),
      body: JSON.stringify({
        items: items.map((i) => ({ product_id: i.product.id, quantity: i.quantity, flavor: i.flavor })),
        delivery_method: state.deliveryMethod,
        delivery_address: address,
        phone,
        comment,
        payment_method: state.paymentMethod,
      }),
    });
    const data = await res.json();
    if (!res.ok) {
      showToast(data.detail || "Ошибка при оформлении");
      btn.disabled = false;
      btn.textContent = "Повторить попытку";
      return;
    }

    haptic("medium");
    state.cart = {};
    saveCart();
    loadCatalog();

    const pay = data.payment;
    const payTarget = pay.method === "card" ? pay.card : `${pay.sbp_phone} (${pay.sbp_bank})`;
    document.getElementById("cartModalBody").innerHTML = `
      <div style="text-align:center;padding:8px 0">
        <div style="font-size:38px">✅</div>
        <h3 style="margin:6px 0">Заказ #${data.order.id} создан!</h3>
        <div style="color:var(--muted);font-size:13px">Переведите точную сумму и отправьте скриншот чека в боте.</div>
      </div>
      <div class="pay-box">
        <div><strong>Сумма:</strong> ${pay.amount} ₽</div>
        <div><strong>Реквизиты:</strong> ${payTarget}</div>
        <div><strong>Комментарий:</strong> ${pay.comment}</div>
        <button class="copy-btn" onclick="copyText('${payTarget}')">📋 Скопировать реквизиты</button>
      </div>
      <button class="primary-btn full-btn" onclick="tg ? tg.close() : closeModal('cartModal')">
        Вернуться в бот и отправить чек
      </button>
    `;
  } catch (err) {
    showToast("Сетевая ошибка");
    btn.disabled = false;
  }
};

window.copyText = function (txt) {
  navigator.clipboard?.writeText(txt);
  showToast("Скопировано!");
};

async function openOrders() {
  openModal("ordersModal");
  const body = document.getElementById("ordersModalBody");
  body.innerHTML = `<div class="loading">Загрузка заказов...</div>`;
  try {
    const res = await fetch("/api/orders/my", { headers: apiHeaders() });
    if (!res.ok) {
      body.innerHTML = `<div class="empty-state">Откройте магазин из Telegram, чтобы видеть свои заказы.</div>`;
      return;
    }
    const data = await res.json();
    if (!data.orders.length) {
      body.innerHTML = `<div class="empty-state">У вас пока нет заказов.</div>`;
      return;
    }
    body.innerHTML = data.orders
      .map(
        (o) => `
        <div class="order-card">
          <div style="display:flex;justify-content:space-between;margin-bottom:6px">
            <strong>Заказ #${o.id}</strong>
            <span>${o.status_label}</span>
          </div>
          <div style="color:var(--muted);margin-bottom:6px">
            ${o.items.map((i) => `${i.product_name} × ${i.quantity}`).join("<br>")}
          </div>
          <strong>Итого: ${o.total_amount} ₽</strong>
        </div>`
      )
      .join("");
  } catch (_) {
    body.innerHTML = `<div class="empty-state">Ошибка загрузки.</div>`;
  }
}

// Event bindings
document.getElementById("searchInput").addEventListener("input", (e) => {
  state.search = e.target.value.trim();
  clearTimeout(window._searchTimer);
  window._searchTimer = setTimeout(loadCatalog, 220);
});

document.getElementById("inStockOnly").addEventListener("change", (e) => {
  state.inStockOnly = e.target.checked;
  loadCatalog();
});

document.getElementById("openCartBtn").addEventListener("click", () => {
  renderCartModal();
  openModal("cartModal");
});

document.getElementById("ordersBtn").addEventListener("click", openOrders);
document.getElementById("requestBtn").addEventListener("click", () => openRequestModal());
document.getElementById("randomPickBtn").addEventListener("click", () => {
  const available = state.products.filter((p) => p.stock > 0);
  if (!available.length) return;
  const pick = available[Math.floor(Math.random() * available.length)];
  const flavors = getFlavors(pick);
  const randomFlavor = flavors[Math.floor(Math.random() * flavors.length)];
  state.selectedFlavors[pick.id] = randomFlavor;
  haptic("medium");
  renderProducts();
  setTimeout(() => {
    const card = document.getElementById(`card-${pick.id}`);
    if (card) {
      card.scrollIntoView({ behavior: "smooth", block: "center" });
      card.classList.add("card-highlight");
      setTimeout(() => card.classList.remove("card-highlight"), 2200);
    }
  }, 40);
  showToast(`🎲 Выбор дня: ${pick.name} — ${randomFlavor}`);
});

window.openRequestModal = function (prefillModel = "") {
  const body = document.getElementById("requestModalBody");
  state.reqCategory = "Одноразки";
  body.innerHTML = `
    <p style="font-size:13px;color:var(--muted);margin-top:0">
      Укажите желаемую модель, бренд и вкус. Мы получим заявку и напишем вам о наличии и цене.
    </p>
    <div class="form-group">
      <label>Категория</label>
      <div class="seg-group" id="reqCatGroup">
        <button type="button" class="seg-btn active" onclick="setReqCat(this, 'Одноразки')">Одноразки</button>
        <button type="button" class="seg-btn" onclick="setReqCat(this, 'Снюс')">Снюс</button>
        <button type="button" class="seg-btn" onclick="setReqCat(this, 'Жидкости')">Жидкости</button>
        <button type="button" class="seg-btn" onclick="setReqCat(this, 'Другое')">Другое</button>
      </div>
    </div>
    <div class="form-group">
      <label>Модель / бренд *</label>
      <input id="reqModelInput" type="text" placeholder="Например: Waka soPro 10000 или Iceberg" value="${prefillModel}" />
    </div>
    <div class="form-group">
      <label>Вкус и крепость *</label>
      <input id="reqFlavorInput" type="text" placeholder="Например: Киви-клубника, 20 мг" />
    </div>
    <div class="form-group">
      <label>Комментарий (количество, пожелания)</label>
      <input id="reqCommentInput" type="text" placeholder="Например: нужно 2 шт. к пятнице" />
    </div>
    <button id="submitRequestBtn" class="primary-btn full-btn" onclick="submitProductRequest()">
      Отправить заявку
    </button>
  `;
  openModal("requestModal");
};

window.setReqCat = function (btn, cat) {
  state.reqCategory = cat;
  document.querySelectorAll("#reqCatGroup .seg-btn").forEach((b) => b.classList.remove("active"));
  btn.classList.add("active");
};

window.submitProductRequest = async function () {
  const model = document.getElementById("reqModelInput").value.trim();
  const flavor = document.getElementById("reqFlavorInput").value.trim();
  const comment = document.getElementById("reqCommentInput").value.trim();

  if (!model || !flavor) {
    showToast("Укажите модель и вкус");
    return;
  }

  const btn = document.getElementById("submitRequestBtn");
  btn.disabled = true;
  btn.textContent = "Отправляем...";

  try {
    const res = await fetch("/api/requests", {
      method: "POST",
      headers: apiHeaders(),
      body: JSON.stringify({
        category: state.reqCategory || "Одноразки",
        model_name: model,
        flavor,
        comment,
      }),
    });
    if (!res.ok) {
      const data = await res.json().catch(() => ({}));
      showToast(data.detail || "Ошибка отправки заявки");
      btn.disabled = false;
      btn.textContent = "Отправить заявку";
      return;
    }
    haptic("medium");
    document.getElementById("requestModalBody").innerHTML = `
      <div style="text-align:center;padding:20px 8px">
        <div style="font-size:40px">✨</div>
        <h3 style="margin:8px 0">Заявка отправлена!</h3>
        <p style="font-size:13px;color:var(--muted)">
          Мы получили ваш запрос на <strong>${model}</strong> (${flavor}) и скоро свяжемся с вами в Telegram.
        </p>
        <button class="primary-btn full-btn" onclick="closeModal('requestModal')">Отлично</button>
      </div>
    `;
  } catch (_) {
    showToast("Сетевая ошибка");
    btn.disabled = false;
    btn.textContent = "Отправить заявку";
  }
};

document.querySelectorAll("[data-close]").forEach((btn) => {
  btn.addEventListener("click", () => closeModal(btn.dataset.close));
});
document.querySelectorAll(".modal-backdrop").forEach((bg) => {
  bg.addEventListener("click", () => bg.parentElement.classList.add("hidden"));
});

loadCatalog();
