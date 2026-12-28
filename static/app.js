const byId = (id) => document.getElementById(id);
const fileInput = byId("file");
const image = byId("image");
const canvas = byId("canvas");
const context = canvas.getContext("2d");
const corners = [];
const contours = [];
let current = [];
let file;
let imageUrl;
let demoPhoto = false;
let mode = "auto";
let automaticAvailable = false;
let busy = false;
let findingWall = false;
let draggedCorner = -1;
let suppressClick = false;
let lastInspection;
let detected = [];
let detectionKey;
const excluded = new Set();
let hoveredDetection = -1;

const formatPercent = new Intl.NumberFormat("ru", { maximumFractionDigits: 4 });
const modes = { auto: "Автоматическая разметка", review: "Проверенная разметка" };

function showError(message) {
  byId("error").textContent = message;
  byId("error").hidden = !message;
}

function clearResult() {
  lastInspection = undefined;
  byId("decision").value = "";
  byId("count").value = "—";
  byId("percent").value = "—";
  byId("result").hidden = true;
  showError("");
}

function drawPolygon(points, color, closed, showPoints = true) {
  if (!points.length) return;
  const positions = points.map(([x, y]) => [x * canvas.clientWidth, y * canvas.clientHeight]);
  context.beginPath();
  context.moveTo(...positions[0]);
  for (const point of positions.slice(1)) context.lineTo(...point);
  if (closed) context.closePath();
  context.strokeStyle = color;
  context.lineWidth = 2.5;
  context.stroke();
  if (closed) {
    context.globalAlpha = 0.18;
    context.fillStyle = color;
    context.fill();
    context.globalAlpha = 1;
  }
  for (const [x, y] of showPoints ? positions : []) {
    context.beginPath();
    context.arc(x, y, 4, 0, Math.PI * 2);
    context.fillStyle = color;
    context.fill();
    context.strokeStyle = "white";
    context.lineWidth = 1.5;
    context.stroke();
  }
}

function draw() {
  const ratio = Math.min(window.devicePixelRatio || 1, 2);
  canvas.width = Math.round(canvas.clientWidth * ratio);
  canvas.height = Math.round(canvas.clientHeight * ratio);
  context.setTransform(ratio, 0, 0, ratio, 0, 0);
  drawPolygon(corners, "#2166ca", corners.length === 4);
  if (mode === "review") {
    detected.forEach((points, index) => {
      if (excluded.has(index) && hoveredDetection !== index) return;
      drawPolygon(points, hoveredDetection === index ? "#8b29d7" : "#ed4e29", true, false);
    });
  }
  if (mode === "review") {
    for (const points of contours) drawPolygon(points, "#ed4e29", true);
    drawPolygon(current, "#ed4e29", false);
  }
}

function showDetections() {
  const controls = byId("review-controls");
  controls.replaceChildren();
  for (const [index] of detected.entries()) {
    const label = document.createElement("label");
    const checkbox = document.createElement("input");
    checkbox.type = "checkbox";
    checkbox.checked = !excluded.has(index);
    checkbox.addEventListener("change", () => {
      if (checkbox.checked) excluded.delete(index);
      else excluded.add(index);
      clearResult();
      update();
    });
    const highlight = (active) => {
      hoveredDetection = active ? index : -1;
      draw();
    };
    label.addEventListener("pointerenter", () => highlight(true));
    label.addEventListener("pointerleave", () => highlight(false));
    checkbox.addEventListener("focus", () => highlight(true));
    checkbox.addEventListener("blur", () => highlight(false));
    label.append(checkbox, " Пробоина " + (index + 1));
    controls.append(label);
  }
}

function update() {
  const hasMarkup = Boolean(corners.length || current.length || contours.length);
  fileInput.disabled = busy;
  byId("placeholder").setAttribute("aria-disabled", String(busy));
  byId("replace-photo").hidden = !file;
  byId("photo-tools").hidden = !file;
  byId("photo-tip").hidden = Boolean(file);
  byId("find-wall").disabled = busy || !file || mode === "review" || Boolean(current.length || contours.length);
  byId("undo").disabled = busy || !hasMarkup;
  byId("reset").disabled = busy || !hasMarkup;
  byId("try-demo").disabled = busy;
  byId("review").hidden = mode !== "auto" || !lastInspection;
  byId("review-controls").hidden = mode !== "review" || !detected.length;
  for (const checkbox of byId("review-controls").querySelectorAll("input")) checkbox.disabled = busy;
  byId("close-contour").hidden = mode === "auto" || !file || corners.length !== 4;
  byId("close-contour").disabled = busy || current.length < 3;
  byId("restart-analysis").hidden = mode !== "review";
  byId("restart-analysis").disabled = busy;
  byId("calculate").disabled = busy || !automaticAvailable || !file || corners.length !== 4 || current.length > 0;
  byId("calculate-label").textContent = mode === "review" ? "Пересчитать результат" : "Проверить стенку";
  byId("download-report").disabled = busy || !lastInspection;
  const activeStep = lastInspection ? "step-report" : file ? "step-wall" : "step-photo";
  for (const step of document.querySelectorAll(".workflow li")) {
    if (step.id === activeStep) step.setAttribute("aria-current", "step");
    else step.removeAttribute("aria-current");
  }
  byId("wall-instruction").textContent = corners.length === 4
    ? (mode === "review" || current.length || contours.length
      ? "Границы стенки зафиксированы для этого осмотра."
      : "При необходимости перетащите точки синей рамки на углы стенки.")
    : "Отметьте четыре угла по часовой стрелке, начиная с верхнего левого.";
  byId("mode-title").textContent = mode === "review" ? "Проверка разметки" : "Поиск пробоин";
  byId("mode-instruction").textContent = mode === "review"
    ? "Снимите отметки с лишних пробоин. Пропущенные обведите на фото и завершите контур."
    : "Модель отметит пробоины на выбранной стенке.";
  if (findingWall) byId("progress").textContent = "Ищем углы стенки…";
  else if (busy) byId("progress").textContent = "Анализируем фотографию…";
  else if (!file) byId("progress").textContent = "Загрузите фотографию.";
  else if (corners.length < 4) byId("progress").textContent = "Углы стенки: " + corners.length + " из 4.";
  else if (!automaticAvailable) byId("progress").textContent = "Ожидаем подключения модели.";
  else if (mode === "review") byId("progress").textContent = "Оставлено пробоин: " + (detected.length - excluded.size) + ". Добавлено: " + contours.length + ".";
  else byId("progress").textContent = "Стенка размечена. Можно запускать анализ.";
  draw();
}

function resetMarkup() {
  mode = "auto";
  corners.length = 0;
  contours.length = 0;
  current = [];
  detected = [];
  detectionKey = undefined;
  excluded.clear();
  showWallMessage("");
  clearResult();
  update();
}

function showWallMessage(message) {
  byId("wall-message").textContent = message;
  byId("wall-message").hidden = !message;
}

async function requestJson(path, options, fallback) {
  const response = await fetch(path, options);
  const result = await response.json().catch(() => null);
  if (!response.ok || !result) {
    throw new Error(typeof result?.detail === "string" ? result.detail : fallback);
  }
  return result;
}

async function findWall() {
  if (!file || busy) return;
  busy = true;
  findingWall = true;
  clearResult();
  showWallMessage("");
  update();
  const form = new FormData();
  form.append("file", file);
  try {
    const result = await requestJson("/api/wall-suggestion", { method: "POST", body: form },
      "Не удалось определить границы стенки.");
    if (result.corners) {
      corners.splice(0, corners.length, ...result.corners);
      showWallMessage("Проверьте синюю рамку. Если нужно, перетащите углы.");
    } else {
      showWallMessage("Границы не определились. Отметьте углы вручную или загрузите фото одной стенки целиком.");
    }
  } catch (error) {
    showError(error.message);
  } finally {
    findingWall = false;
    busy = false;
    update();
  }
}

function openPhoto(selected, isDemo = false) {
  if (!selected || busy) return;
  if (selected.size > 16 * 1024 * 1024) {
    showError("Размер файла превышает 16 МБ.");
    return;
  }
  const url = URL.createObjectURL(selected);
  if (imageUrl) URL.revokeObjectURL(imageUrl);
  imageUrl = url;
  file = null;
  demoPhoto = isDemo;
  byId("receipt-note").value = "";
  const shipment = byId("shipment");
  if (isDemo && !shipment.value.trim()) shipment.value = "ДЕМО-001";
  else if (!isDemo && shipment.value === "ДЕМО-001") shipment.value = "";
  byId("image-stage").hidden = true;
  byId("placeholder").hidden = false;
  byId("file-info").hidden = true;
  resetMarkup();
  image.onload = () => {
    if (imageUrl !== url) return;
    file = selected;
    byId("image-stage").hidden = false;
    byId("placeholder").hidden = true;
    const info = byId("file-info");
    info.textContent = selected.name + " · " + image.naturalWidth + " × " + image.naturalHeight;
    info.title = selected.name;
    info.hidden = false;
    findWall();
  };
  image.onerror = () => {
    if (imageUrl === url) showError("Не удалось открыть изображение. Выберите JPEG, PNG или WebP.");
  };
  image.src = url;
}

fileInput.addEventListener("change", () => {
  const selected = fileInput.files[0];
  fileInput.value = "";
  openPhoto(selected);
});

document.addEventListener("paste", (event) => {
  const clipboard = event.clipboardData;
  if (!clipboard) return;
  if (event.target.closest?.('input:not([type="file"]), textarea, [contenteditable="true"]')
      && clipboard.getData("text/plain")) return;
  const entry = Array.from(clipboard.items).find((item) => item.kind === "file" && item.type.startsWith("image/"));
  const picture = entry?.getAsFile() ?? Array.from(clipboard.files).find((file) => file.type.startsWith("image/"));
  if (!picture) return;
  event.preventDefault();
  openPhoto(picture);
});

byId("try-demo").addEventListener("click", async () => {
  const button = byId("try-demo");
  button.disabled = true;
  try {
    const response = await fetch("/static/parcel-demo.webp");
    if (!response.ok) throw new Error("Не удалось открыть пример фотографии.");
    openPhoto(new File([await response.blob()], "demo-parcel.webp", { type: "image/webp" }), true);
  } catch {
    showError("Не удалось открыть пример фотографии.");
  } finally {
    button.disabled = busy;
  }
});

const sourcePanel = byId("placeholder").closest("section");
sourcePanel.addEventListener("dragover", (event) => {
  event.preventDefault();
  event.dataTransfer.dropEffect = busy ? "none" : "copy";
  byId("placeholder").classList.toggle("dragging", !busy);
});
sourcePanel.addEventListener("dragleave", (event) => {
  if (!sourcePanel.contains(event.relatedTarget)) byId("placeholder").classList.remove("dragging");
});
sourcePanel.addEventListener("drop", (event) => {
  event.preventDefault();
  byId("placeholder").classList.remove("dragging");
  openPhoto(event.dataTransfer.files[0]);
});

function canvasPoint(event, bounds) {
  return [
    Math.max(0, Math.min(1, (event.clientX - bounds.left) / bounds.width)),
    Math.max(0, Math.min(1, (event.clientY - bounds.top) / bounds.height)),
  ];
}

canvas.addEventListener("pointerdown", (event) => {
  suppressClick = false;
  if (busy || mode === "review" || corners.length !== 4 || current.length || contours.length) return;
  const bounds = canvas.getBoundingClientRect();
  const [x, y] = canvasPoint(event, bounds);
  draggedCorner = corners.findIndex(([cx, cy]) => Math.hypot((cx - x) * bounds.width, (cy - y) * bounds.height) < 14);
  if (draggedCorner === -1) return;
  suppressClick = true;
  canvas.setPointerCapture(event.pointerId);
  canvas.classList.add("adjusting");
});

canvas.addEventListener("pointermove", (event) => {
  if (draggedCorner === -1) return;
  corners[draggedCorner] = canvasPoint(event, canvas.getBoundingClientRect());
  clearResult();
  draw();
});

canvas.addEventListener("lostpointercapture", () => {
  draggedCorner = -1;
  canvas.classList.remove("adjusting");
});

canvas.addEventListener("click", (event) => {
  if (!file || busy || suppressClick) return;
  const point = canvasPoint(event, canvas.getBoundingClientRect());
  if (corners.length < 4) {
    corners.push(point);
    if (corners.length === 4) showWallMessage("");
  }
  else if (mode === "review" && current.length < 400 && contours.length < 100) current.push(point);
  else return;
  clearResult();
  update();
});

byId("find-wall").addEventListener("click", findWall);
byId("reset").addEventListener("click", resetMarkup);
byId("undo").addEventListener("click", () => {
  if (mode === "review" && current.length) current.pop();
  else if (mode === "review" && contours.length) {
    current = contours.pop();
    current.pop();
  } else {
    if (mode === "review") mode = "auto";
    corners.pop();
    contours.length = 0;
    current = [];
    showWallMessage("");
  }
  clearResult();
  update();
});

byId("close-contour").addEventListener("click", () => {
  contours.push(current);
  current = [];
  update();
});

byId("review").addEventListener("click", () => {
  if (lastInspection?.mode !== "auto") return;
  detected = lastInspection.detections || [];
  detectionKey = lastInspection.detection_key;
  excluded.clear();
  hoveredDetection = -1;
  contours.length = 0;
  current = [];
  mode = "review";
  showDetections();
  clearResult();
  update();
  byId("photo").scrollIntoView({ block: "nearest", behavior: "auto" });
});

byId("restart-analysis").addEventListener("click", () => {
  mode = "auto";
  current = [];
  contours.length = 0;
  clearResult();
  update();
});

function updateResultShipment() {
  const shipment = byId("shipment").value.trim();
  const reference = byId("result-shipment");
  reference.textContent = shipment ? "Отправление № " + shipment : "";
  reference.hidden = !shipment;
}

byId("shipment").addEventListener("input", updateResultShipment);

byId("calculate").addEventListener("click", async () => {
  busy = true;
  clearResult();
  update();
  const form = new FormData();
  form.append("file", file);
  form.append("inspection", JSON.stringify({
    corners, mode, contours: mode === "auto" ? [] : contours,
    excluded_detections: mode === "review" ? [...excluded] : [],
    detection_key: mode === "review" ? detectionKey : undefined,
  }));
  try {
    const result = await requestJson("/api/inspections", { method: "POST", body: form },
      "Не удалось выполнить расчёт. Проверьте соединение и повторите.");
    lastInspection = { ...result, date: new Date() };
    byId("count").value = result.puncture_count;
    byId("percent").value = formatPercent.format(result.damaged_percent) + " %";
    byId("preview-image").src = result.preview;
    byId("download").href = result.preview;
    byId("result-mode").textContent = modes[result.mode] + (demoPhoto ? " · демонстрационный пример" : "");
    updateResultShipment();
    const panel = byId("result");
    panel.hidden = false;
    panel.focus({ preventScroll: true });
    panel.scrollIntoView({ block: "nearest", behavior: "auto" });
  } catch (error) {
    showError(error.message);
  } finally {
    busy = false;
    update();
  }
});

function escapeHtml(text) {
  return String(text).replace(/[&<>"']/g, (character) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[character]);
}

byId("new-inspection").addEventListener("click", () => {
  if (imageUrl) URL.revokeObjectURL(imageUrl);
  imageUrl = undefined;
  image.removeAttribute("src");
  file = null;
  demoPhoto = false;
  byId("shipment").value = "";
  byId("receipt-note").value = "";
  byId("image-stage").hidden = true;
  byId("placeholder").hidden = false;
  byId("file-info").hidden = true;
  resetMarkup();
  byId("shipment").focus();
});

byId("report-form").addEventListener("submit", (event) => {
  event.preventDefault();
  if (!lastInspection) return;
  const { mode, puncture_count, damaged_percent, preview, date } = lastInspection;
  const shipment = byId("shipment").value.trim();
  const decision = byId("decision").selectedOptions[0].textContent;
  const note = byId("receipt-note").value.trim();
  const documentText = `<!doctype html>
<html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Отчёт приёмки</title>
<style>body{max-width:920px;margin:2rem auto;padding:0 1rem;font:1rem/1.5 system-ui;color:#101629}
img{display:block;max-width:100%;margin-top:1rem}dt{font-weight:650}dd{margin:0 0 .7rem;white-space:pre-wrap;overflow-wrap:anywhere}</style>
<h1>Отчёт приёмки</h1>
${demoPhoto ? "<p><strong>Демонстрационный пример</strong></p>" : ""}
<dl><dt>Номер отправления</dt><dd>${escapeHtml(shipment)}</dd>
<dt>Время осмотра</dt><dd>${date.toLocaleString("ru-RU")}</dd>
<dt>Решение сотрудника</dt><dd>${escapeHtml(decision)}</dd>
${note ? `<dt>Комментарий</dt><dd>${escapeHtml(note)}</dd>` : ""}
<dt>Пробоины на осмотренной стенке</dt><dd>${puncture_count}</dd>
<dt>Доля площади стенки</dt><dd>${formatPercent.format(damaged_percent)} %</dd>
<dt>Способ разметки</dt><dd>${modes[mode]}</dd></dl>
<img src="${escapeHtml(preview)}" alt="Выровненная стенка с отмеченными пробоинами"></html>`;
  const url = URL.createObjectURL(new Blob([documentText], { type: "text/html;charset=utf-8" }));
  const link = document.createElement("a");
  link.href = url;
  const filename = shipment.replace(/[^\p{L}\p{N}._-]+/gu, "-").slice(0, 48);
  link.download = `receipt-${filename}.html`;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
});

new ResizeObserver(draw).observe(byId("photo"));
const serviceStatus = byId("service-status");
requestJson("/api/status", undefined, "Сервис недоступен.")
  .then((status) => {
    automaticAvailable = status.automatic_available;
    serviceStatus.textContent = automaticAvailable ? "Модель готова" : "Модель недоступна";
    serviceStatus.dataset.state = automaticAvailable ? "ready" : "pending";
    update();
  })
  .catch(() => {
    serviceStatus.textContent = "Сервис недоступен";
    serviceStatus.dataset.state = "offline";
    showError("Не удалось подключиться к сервису. Обновите страницу после запуска FastAPI.");
  });
