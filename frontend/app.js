// Xử lý dữ liệu phía trình duyệt: WebSocket -> bản tin GPS -> marker trên bản đồ.
(function () {
  "use strict";

  const cfg = window.APP_CONFIG;

  // ---------- 1. Bản đồ ----------
  const map = L.map("map").setView(cfg.MAP_CENTER, cfg.MAP_ZOOM);
  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19,
    attribution: "&copy; OpenStreetMap contributors"
  }).addTo(map);

  // Mỗi xe có một marker và một dòng trong danh sách, tra theo busId.
  const buses = new Map(); // busId -> { marker, name, meta, lastTime }
  let routeLine = null;

  // ---------- 2. Các phần tử giao diện ----------
  const statusEl = document.getElementById("status");
  const listEl = document.getElementById("bus-list");
  const emptyEl = document.getElementById("empty");
  const fitBtn = document.getElementById("btn-fit");
  const routeBtn = document.getElementById("btn-route");
  const testBtn = document.getElementById("btn-test");

  function setStatus(kind, text) {
    statusEl.className = "status status-" + kind;
    statusEl.textContent = text;
  }

  // ---------- 3. Vẽ tuyến và các trạm ----------
  function textTip(text) {
    const el = document.createElement("span");
    el.textContent = text; // textContent để tên trạm không bị hiểu là mã HTML
    return el;
  }

  function drawRoute(route) {
    routeLine = L.polyline(route.polyline, { color: "#0b6e4f", weight: 5, opacity: 0.8 }).addTo(map);
    route.stops.forEach(function (s, i) {
      const isEnd = i === 0 || i === route.stops.length - 1;
      L.circleMarker([s.lat, s.lng], {
        radius: isEnd ? 6 : 4,
        color: "#17252a",
        weight: 2,
        fillColor: "#ffffff",
        fillOpacity: 1
      }).bindTooltip(textTip(s.name)).addTo(map);
    });
    map.fitBounds(routeLine.getBounds(), { padding: [30, 30] });
  }

  fetch(cfg.ROUTE_URL)
    .then(function (r) {
      if (!r.ok) throw new Error("HTTP " + r.status);
      return r.json();
    })
    .then(drawRoute)
    .catch(function (e) {
      console.warn("Không tải được tuyến:", e);
    });

  // ---------- 4. Chuẩn hóa và kiểm tra bản tin ----------
  // Nếu BusBroadcast quên đổi định dạng DynamoDB ({"S": "..."}, {"N": "..."})
  // thì ở đây vẫn đọc được.
  function unwrap(v) {
    if (v && typeof v === "object") {
      if ("S" in v) return v.S;
      if ("N" in v) return Number(v.N);
    }
    return v;
  }

  function pick(o, names) {
    for (let i = 0; i < names.length; i++) {
      if (o[names[i]] !== undefined && o[names[i]] !== null) return o[names[i]];
    }
    return undefined;
  }

  // Đổi timestamp (chuỗi ISO 8601 hoặc số mili giây) sang mili giây; 0 nếu không đọc được.
  function toMs(v) {
    if (typeof v === "number" && Number.isFinite(v)) return v;
    if (typeof v === "string" && v !== "") {
      const n = Number(v);
      return Number.isFinite(n) ? n : (Date.parse(v) || 0);
    }
    return 0;
  }

  // Trả về bản tin hợp lệ hoặc null nếu thiếu/sai dữ liệu.
  // Nhận cả tên trường đã thống nhất (latitude, longitude, speed, routeId, timestamp)
  // lẫn tên ngắn của chương trình mô phỏng (lat, lng, speedKmh, route, ts).
  function parse(raw) {
    const m = {};
    Object.keys(raw).forEach(function (k) { m[k] = unwrap(raw[k]); });

    const busId = m.busId;
    const lat = Number(pick(m, ["latitude", "lat"]));
    const lng = Number(pick(m, ["longitude", "lng"]));
    if (typeof busId !== "string" || busId === "") return null;
    if (!Number.isFinite(lat) || lat < -90 || lat > 90) return null;
    if (!Number.isFinite(lng) || lng < -180 || lng > 180) return null;

    const speed = Number(pick(m, ["speed", "speedKmh"]));
    const route = pick(m, ["routeId", "route"]);
    const next = m.nextStop;
    const toNext = Number(m.distToNextStopM);
    return {
      busId: busId,
      routeId: route === undefined ? "" : String(route),
      latitude: lat,
      longitude: lng,
      speed: Number.isFinite(speed) ? speed : null,
      time: toMs(pick(m, ["timestamp", "ts"])),
      nextStop: typeof next === "string" ? next : "",
      distToNext: Number.isFinite(toNext) ? toNext : null
    };
  }

  // ---------- 5. Cập nhật marker và danh sách ----------
  function makeIcon(busId) {
    const el = document.createElement("div");
    el.className = "bus-pin";
    const digits = busId.match(/(\d+)$/);
    el.textContent = digits ? digits[1].slice(-2) : busId.slice(-2); // textContent: không chèn mã HTML
    return L.divIcon({ html: el, className: "", iconSize: [36, 36], iconAnchor: [18, 18] });
  }

  function createBus(msg) {
    const marker = L.marker([msg.latitude, msg.longitude], { icon: makeIcon(msg.busId) }).addTo(map);

    const item = document.createElement("li");
    const name = document.createElement("div");
    name.className = "bus-name";
    const meta = document.createElement("div");
    meta.className = "bus-meta";
    item.append(name, meta);
    listEl.appendChild(item);

    const entry = { marker: marker, name: name, meta: meta, lastTime: 0 };
    buses.set(msg.busId, entry);
    emptyEl.hidden = true;
    return entry;
  }

  function updateBus(msg) {
    let entry = buses.get(msg.busId);

    if (!entry) {
      entry = createBus(msg);
    } else if (msg.time && msg.time < entry.lastTime) {
      return; // bản tin cũ hơn bản tin đã nhận: bỏ qua, giống quy tắc của BusIngest
    }

    entry.lastTime = msg.time || entry.lastTime;
    entry.marker.setLatLng([msg.latitude, msg.longitude]);
    entry.name.textContent = msg.busId + (msg.routeId ? " - tuyến " + msg.routeId : "");

    const parts = [];
    if (msg.speed !== null) parts.push(msg.speed.toFixed(0) + " km/h");
    if (msg.nextStop) {
      parts.push("trạm kế: " + msg.nextStop + (msg.distToNext !== null ? " (" + msg.distToNext + " m)" : ""));
    }
    parts.push(msg.time ? new Date(msg.time).toLocaleTimeString("vi-VN") : "không rõ giờ");
    entry.meta.textContent = parts.join(" - ");
  }

  fitBtn.addEventListener("click", function () {
    const points = Array.from(buses.values()).map(function (b) { return b.marker.getLatLng(); });
    if (points.length > 0) map.fitBounds(L.latLngBounds(points), { padding: [40, 40], maxZoom: 17 });
  });

  routeBtn.addEventListener("click", function () {
    if (routeLine) map.fitBounds(routeLine.getBounds(), { padding: [30, 30] });
  });

  // ---------- 6. WebSocket ----------
  let ws = null;
  let retry = 0;
  let pingTimer = null;
  let testTimer = null;
  let testStep = 0;

  function connect() {
    setStatus("connecting", "Đang kết nối...");
    ws = new WebSocket(cfg.WS_URL);

    ws.onopen = function () {
      retry = 0;
      setStatus("open", "Đã kết nối");
      // Kết nối nhàn rỗi quá 10 phút sẽ bị API Gateway đóng, nên gửi ping mỗi 5 phút.
      pingTimer = setInterval(function () {
        send({ action: "ping" });
      }, 5 * 60 * 1000);
      if (testBtn.getAttribute("aria-pressed") === "true") startTest();
    };

    ws.onmessage = function (event) {
      let data;
      try {
        data = JSON.parse(event.data);
      } catch (e) {
        console.warn("Bản tin không phải JSON:", event.data);
        return;
      }
      const msg = (data && typeof data === "object") ? parse(data) : null;
      if (!msg) {
        console.warn("Bản tin GPS không hợp lệ:", data);
        return;
      }
      updateBus(msg);
    };

    ws.onclose = function () {
      clearInterval(pingTimer);
      stopTestTimer();
      setStatus("closed", "Mất kết nối, đang thử lại...");
      // Kết nối cũng bị đóng sau tối đa 2 giờ, nên luôn tự nối lại.
      const wait = Math.min(1000 * Math.pow(2, retry), 15000);
      retry += 1;
      setTimeout(connect, wait);
    };

    ws.onerror = function () {
      ws.close();
    };
  }

  function send(obj) {
    if (ws && ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify(obj));
  }

  // ---------- 7. Dữ liệu thử ----------
  // Gửi yêu cầu {action:"test"} lên route $default; Lambda thử trả về tọa độ giả của 5 xe.
  function startTest() {
    stopTestTimer();
    testTimer = setInterval(function () {
      testStep += 1;
      send({ action: "test", step: testStep });
    }, 2000);
  }

  function stopTestTimer() {
    if (testTimer) clearInterval(testTimer);
    testTimer = null;
  }

  function setTest(on) {
    testBtn.setAttribute("aria-pressed", on ? "true" : "false");
    testBtn.textContent = "Dữ liệu thử: " + (on ? "bật" : "tắt");
    if (on) startTest(); else stopTestTimer();
  }

  testBtn.addEventListener("click", function () {
    setTest(testBtn.getAttribute("aria-pressed") !== "true");
  });

  // ---------- 8. Chạy ----------
  setTest(Boolean(cfg.TEST_MODE));
  connect();
})();
