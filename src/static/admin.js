const state = { token: localStorage.getItem("uhw_admin_token") || "", user: null, rooms: [] };
const $ = (id) => document.getElementById(id);
const notice = (text, err = false) => { $("notice").textContent = text; $("notice").className = err ? "notice error" : "notice"; };
const authHeaders = () => ({ "Content-Type": "application/json", Authorization: `Bearer ${state.token}` });
const money = (cents) => `${(cents / 100).toLocaleString("vi-VN")} đ`;

async function api(path, options = {}) {
  const res = await fetch(path, { ...options, headers: { ...authHeaders(), ...(options.headers || {}) } });
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || "Request failed");
  return data;
}

async function login() {
  const res = await fetch("/api/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email: $("email").value, password: $("password").value }),
  });
  const data = await res.json();
  if (!res.ok || data.user.role !== "organizer") throw new Error("Không có quyền admin");
  state.token = data.token;
  state.user = data.user;
  localStorage.setItem("uhw_admin_token", state.token);
  $("who").textContent = `${data.user.full_name} (${data.user.role})`;
  notice("Đã đăng nhập admin");
  await loadAdmin();
}

async function logout() {
  if (state.token) {
    await fetch("/api/logout", {
      method: "POST",
      headers: authHeaders(),
    }).catch(() => {});
  }
  state.token = "";
  state.user = null;
  localStorage.removeItem("uhw_admin_token");
  $("who").textContent = "Chưa đăng nhập";
  $("workshops").innerHTML = "";
  $("stats").innerHTML = "";
  $("jobs").innerHTML = "";
  notice("Đã đăng xuất admin");
}

async function loadAdmin() {
  const data = await api("/api/admin/workshops");
  state.rooms = data.rooms;
  $("rooms").innerHTML = state.rooms.map((r) => `<option value="${r.id}">${r.name}</option>`).join("");
  renderWorkshops(data.workshops);
  await Promise.all([loadStats(), loadJobs()]);
}

function statusClass(status) {
  if (status === "published") return "ok";
  if (status === "cancelled") return "danger";
  return "warn";
}

function renderWorkshops(items) {
  $("workshops").innerHTML = `
    <div class="table-wrap">
      <table>
        <thead>
          <tr><th>Workshop</th><th>Thời gian</th><th>Phòng</th><th>Giá</th><th>Trạng thái</th><th>AI Summary</th><th></th></tr>
        </thead>
        <tbody>${items.map((w) => `
          <tr>
            <td><b>${w.title}</b><br><span class="speaker">${w.speaker}</span></td>
            <td>${new Date(w.starts_at).toLocaleString("vi-VN")}</td>
            <td>${w.room_name}<br><span class="pill">${w.capacity} chỗ</span></td>
            <td>${money(w.price_cents)}</td>
            <td><span class="pill ${statusClass(w.status)}">${w.status}</span></td>
            <td>
              <p>${w.summary || "Chưa có summary."}</p>
              <input type="file" accept="application/pdf,text/plain" onchange="uploadPdf('${w.id}', this.files[0])">
            </td>
            <td><button class="warn" onclick="cancelWorkshop('${w.id}')">Hủy</button></td>
          </tr>
        `).join("")}</tbody>
      </table>
    </div>`;
}

async function loadStats() {
  const data = await api("/api/admin/stats");
  $("stats").innerHTML = `
    <div class="row">
      <span>Payment circuit</span>
      <span class="pill ${data.payment_circuit.state === "CLOSED" ? "ok" : "danger"}">${data.payment_circuit.state} · ${data.payment_circuit.failures} lỗi</span>
    </div>
    ${data.stats.map((s) => `<div class="row"><span>${s.title}</span><span>${s.confirmed || 0}/${s.capacity} đăng ký · ${s.checked_in || 0} check-in</span></div>`).join("")}
  `;
}

async function loadJobs() {
  const data = await api("/api/admin/import-jobs");
  $("jobs").innerHTML = data.jobs.map((j) => `
    <div class="row">
      <span><b>${j.status}</b><br>${j.imported_rows}/${j.total_rows} dòng, skip ${j.skipped_rows}</span>
      <span>${new Date(j.created_at).toLocaleString("vi-VN")}</span>
    </div>
  `).join("") || "<p>Chưa có job.</p>";
}

async function createWorkshop(evt) {
  evt.preventDefault();
  const form = new FormData(evt.target);
  const body = Object.fromEntries(form.entries());
  body.capacity = Number(body.capacity);
  body.price_cents = Number(body.price_vnd || 0) * 100;
  delete body.price_vnd;
  await api("/api/admin/workshops", { method: "POST", body: JSON.stringify(body) });
  notice("Đã tạo workshop");
  await loadAdmin();
}

async function cancelWorkshop(id) {
  await api(`/api/admin/workshops/${id}`, { method: "DELETE" });
  notice("Đã hủy workshop và gửi thông báo");
  await loadAdmin();
}

async function uploadPdf(id, file) {
  if (!file) return;
  const dataUrl = await new Promise((resolve) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result);
    reader.readAsDataURL(file);
  });
  await api(`/api/admin/workshops/${id}/pdf`, {
    method: "POST",
    body: JSON.stringify({ filename: file.name, content_base64: dataUrl }),
  });
  notice("Đã tạo AI summary");
  await loadAdmin();
}

$("loginBtn").addEventListener("click", () => login().catch((e) => notice(e.message, true)));
$("logoutBtn").addEventListener("click", () => logout().catch((e) => notice(e.message, true)));
$("workshopForm").addEventListener("submit", (e) => createWorkshop(e).catch((err) => notice(err.message, true)));
$("importBtn").addEventListener("click", () => api("/api/admin/import-students", { method: "POST", body: "{}" }).then(loadAdmin).then(() => notice("Đã chạy import CSV")).catch((e) => notice(e.message, true)));
if (state.token) loadAdmin().catch(() => {});
