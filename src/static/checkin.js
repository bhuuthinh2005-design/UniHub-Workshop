const state = { token: localStorage.getItem("uhw_checkin_token") || "" };
const $ = (id) => document.getElementById(id);
const notice = (text, err = false) => { $("notice").textContent = text; $("notice").className = err ? "notice error" : "notice"; };
const getQueue = () => JSON.parse(localStorage.getItem("uhw_checkin_queue") || "[]");
const setQueue = (items) => { localStorage.setItem("uhw_checkin_queue", JSON.stringify(items)); renderQueue(); };
const authHeaders = () => ({ "Content-Type": "application/json", Authorization: `Bearer ${state.token}` });

function updateNet() {
  $("net").textContent = navigator.onLine ? "online" : "offline";
  $("net").className = navigator.onLine ? "online" : "offline";
}

async function login() {
  const res = await fetch("/api/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email: $("email").value, password: $("password").value }),
  });
  const data = await res.json();
  if (!res.ok || data.user.role !== "checkin") throw new Error("Không có quyền check-in");
  state.token = data.token;
  localStorage.setItem("uhw_checkin_token", state.token);
  notice("Đã đăng nhập check-in");
}

async function logout() {
  if (state.token) {
    await fetch("/api/logout", {
      method: "POST",
      headers: authHeaders(),
    }).catch(() => {});
  }
  state.token = "";
  localStorage.removeItem("uhw_checkin_token");
  notice("Đã đăng xuất check-in");
}

function addEvent(token) {
  token = (token || $("qrToken").value || "").trim();
  if (!token) return notice("Thiếu QR token", true);
  const event = {
    device_event_id: `dev_${Date.now()}_${Math.random().toString(16).slice(2)}`,
    qr_token: token,
    scanned_at: new Date().toISOString(),
  };
  setQueue([...getQueue(), event]);
  $("qrToken").value = "";
  notice(navigator.onLine ? "Đã ghi vào hàng đợi, đang thử đồng bộ" : "Mất mạng: đã lưu offline");
  if (navigator.onLine) syncQueue().catch(() => notice("Chưa đồng bộ được, dữ liệu vẫn nằm trong máy", true));
}

async function syncQueue() {
  const queue = getQueue();
  if (!queue.length) return notice("Không có dữ liệu cần đồng bộ");
  const res = await fetch("/api/checkins/sync", {
    method: "POST",
    headers: authHeaders(),
    body: JSON.stringify({ events: queue }),
  });
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || "Sync failed");
  const acceptedIds = new Set(data.results.filter((r) => !["rejected"].includes(r.status)).map((r) => r.device_event_id));
  setQueue(queue.filter((e) => !acceptedIds.has(e.device_event_id)));
  $("results").innerHTML = data.results.map((r) => `
    <div class="row">
      <span>${r.device_event_id}</span>
      <span class="pill ${r.status === "accepted" ? "ok" : r.status === "rejected" ? "danger" : "warn"}">${r.status}${r.reason ? ": " + r.reason : ""}</span>
    </div>
  `).join("");
  notice(`Đã đồng bộ ${acceptedIds.size}/${queue.length} sự kiện`);
}

function renderQueue() {
  const queue = getQueue();
  $("queue").innerHTML = queue.map((e) => `
    <div class="row">
      <code>${e.qr_token}</code>
      <span>${new Date(e.scanned_at).toLocaleString("vi-VN")}</span>
    </div>
  `).join("") || "<p>Hàng đợi trống.</p>";
}

async function startCamera() {
  if (!("BarcodeDetector" in window)) {
    notice("Trình duyệt này chưa hỗ trợ BarcodeDetector native, hãy nhập token thủ công", true);
    return;
  }
  const detector = new BarcodeDetector({ formats: ["qr_code"] });
  const stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment" } });
  const video = $("video");
  video.srcObject = stream;
  video.style.display = "block";
  await video.play();
  const tick = async () => {
    const codes = await detector.detect(video).catch(() => []);
    if (codes[0]?.rawValue) addEvent(codes[0].rawValue);
    if (video.srcObject) requestAnimationFrame(tick);
  };
  tick();
}

$("loginBtn").addEventListener("click", () => login().catch((e) => notice(e.message, true)));
$("logoutBtn").addEventListener("click", () => logout().catch((e) => notice(e.message, true)));
$("addBtn").addEventListener("click", () => addEvent());
$("syncBtn").addEventListener("click", () => syncQueue().catch((e) => notice(e.message, true)));
$("cameraBtn").addEventListener("click", () => startCamera().catch((e) => notice(e.message, true)));
window.addEventListener("online", () => { updateNet(); syncQueue().catch(() => {}); });
window.addEventListener("offline", updateNet);
updateNet();
renderQueue();
