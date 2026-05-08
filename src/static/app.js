const state = {
  token: localStorage.getItem("uhw_token") || "",
  user: JSON.parse(localStorage.getItem("uhw_user") || "null"),
};

const $ = (id) => document.getElementById(id);
const money = (cents) => cents <= 0 ? "Miễn phí" : `${(cents / 100).toLocaleString("vi-VN")} đ`;
const when = (iso) => new Date(iso).toLocaleString("vi-VN");
const headers = () => state.token ? { Authorization: `Bearer ${state.token}` } : {};
const notice = (text, isError = false) => {
  $("notice").textContent = text;
  $("notice").className = isError ? "notice error" : "notice";
};

async function api(path, options = {}) {
  const res = await fetch(path, {
    ...options,
    headers: { "Content-Type": "application/json", ...headers(), ...(options.headers || {}) },
  });
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || data.message || "Request failed");
  return data;
}

async function login() {
  const data = await api("/api/login", {
    method: "POST",
    body: JSON.stringify({ email: $("email").value, password: $("password").value }),
  });
  state.token = data.token;
  state.user = data.user;
  localStorage.setItem("uhw_token", state.token);
  localStorage.setItem("uhw_user", JSON.stringify(state.user));
  notice(`Xin chào ${state.user.full_name}`);
  await loadAll();
}

async function logout() {
  if (state.token) {
    await fetch("/api/logout", {
      method: "POST",
      headers: { "Content-Type": "application/json", ...headers() },
    }).catch(() => {});
  }
  state.token = "";
  state.user = null;
  localStorage.removeItem("uhw_token");
  localStorage.removeItem("uhw_user");
  $("who").textContent = "Chưa đăng nhập";
  notice("Đã đăng xuất");
  await loadAll();
}

async function loadAll() {
  $("who").textContent = state.user ? `${state.user.full_name} (${state.user.role})` : "Chưa đăng nhập";
  const data = await api("/api/workshops").catch(async () => {
    const res = await fetch("/api/workshops");
    return res.json();
  });
  renderWorkshops(data.workshops || []);
  if (state.token) {
    renderTickets((await api("/api/my/registrations")).registrations);
    renderNotifications((await api("/api/my/notifications")).notifications);
  } else {
    renderTickets([]);
    renderNotifications([]);
  }
}

function renderWorkshops(items) {
  $("workshops").innerHTML = items.map((w) => `
    <article class="card workshop-card">
      <div class="card-topline">
        <div>
          <h3>${w.title}</h3>
          <div class="speaker">${w.speaker}</div>
        </div>
        <span class="pill ${w.price_cents ? "warn" : "ok"}">${money(w.price_cents)}</span>
      </div>
      <div class="meta">
        <span class="pill blue">${when(w.starts_at)}</span>
        <span class="pill">${w.room_name}</span>
        <span class="pill ${w.remaining_seats > 0 ? "ok" : "danger"}">${w.remaining_seats}/${w.capacity} chỗ</span>
      </div>
      <p>${w.summary || w.description}</p>
      <img class="room-map" src="${w.map_url}" alt="Sơ đồ phòng ${w.room_name}">
      <button ${w.remaining_seats <= 0 ? "disabled" : ""} onclick="registerWorkshop('${w.id}', ${w.price_cents})">
        ${w.remaining_seats <= 0 ? "Đã hết chỗ" : "Đăng ký workshop"}
      </button>
    </article>
  `).join("");
}

async function registerWorkshop(id, priceCents) {
  if (!state.token) return notice("Bạn cần đăng nhập trước", true);
  const idempotencyKey = `idem_${state.user.id}_${id}_${Date.now()}`;
  try {
    const data = await api(`/api/workshops/${id}/register`, {
      method: "POST",
      headers: { "Idempotency-Key": idempotencyKey },
      body: JSON.stringify({ idempotency_key: idempotencyKey }),
    });
    if (data.registration?.status === "confirmed") {
      notice(priceCents ? "Thanh toán và đăng ký thành công" : "Đăng ký thành công");
    } else {
      notice(data.message || "Đang giữ chỗ, cần thử thanh toán lại");
    }
    await loadAll();
  } catch (err) {
    notice(err.message, true);
  }
}

function renderTickets(items) {
  $("tickets").innerHTML = items.length ? items.map((r) => `
    <div class="row ticket-row">
      <div class="ticket-layout">
        <div>
          <b>${r.title}</b>
          <div class="meta" style="margin:8px 0">
            <span class="pill ${r.status === "confirmed" ? "ok" : "warn"}">${r.status}</span>
            <span class="pill">${when(r.starts_at)}</span>
            <span class="pill">${r.room_name}</span>
          </div>
          <code>${r.qr_token}</code>
        </div>
        ${r.status === "confirmed" ? `<img class="qr" src="/api/registrations/${r.id}/qr.svg?access=${r.qr_access}" alt="QR payload">` : ""}
      </div>
    </div>
  `).join("") : "<p>Chưa có vé. Đăng ký một workshop để nhận QR.</p>";
}

function renderNotifications(items) {
  $("notifications").innerHTML = items.slice(0, 8).map((n) => `
    <div class="row">
      <div>
        <b>${n.title}</b>
        <div class="meta" style="margin:6px 0">
          <span class="pill">${n.channel}</span>
          <span class="pill">${new Date(n.created_at).toLocaleString("vi-VN")}</span>
        </div>
        <span>${n.body}</span>
      </div>
    </div>
  `).join("") || "<p>Chưa có thông báo.</p>";
}

$("loginBtn").addEventListener("click", () => login().catch((e) => notice(e.message, true)));
$("logoutBtn").addEventListener("click", () => logout().catch((e) => notice(e.message, true)));
$("refreshBtn").addEventListener("click", () => loadAll().catch((e) => notice(e.message, true)));
loadAll().catch((e) => notice(e.message, true));
