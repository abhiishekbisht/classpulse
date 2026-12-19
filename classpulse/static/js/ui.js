export function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

export function sanitizeReturnUrl(raw) {
  if (!raw || typeof raw !== "string") return "/studio";
  const trimmed = raw.trim();
  if (!trimmed.startsWith("/") || trimmed.startsWith("//") || trimmed.startsWith("/\\")) {
    return "/studio";
  }
  if (trimmed.startsWith("/login")) return "/studio";
  return trimmed;
}

export function formatTime(iso, timeZone) {
  if (!iso) return "—";
  try {
    return new Date(iso).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit", timeZone });
  } catch {
    return String(iso);
  }
}

export function formatDateTime(iso, timeZone) {
  if (!iso) return "—";
  try {
    return new Date(iso).toLocaleString([], {
      month: "short",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
      timeZone,
    });
  } catch {
    return String(iso);
  }
}

export function formatDuration(seconds) {
  if (seconds === null || seconds === undefined || Number.isNaN(Number(seconds))) return "—";
  const s = Math.max(0, Math.round(Number(seconds)));
  const m = Math.floor(s / 60);
  const rem = s % 60;
  if (m >= 60) {
    const h = Math.floor(m / 60);
    return `${h}h ${m % 60}m`;
  }
  return m > 0 ? `${m}m ${rem}s` : `${rem}s`;
}

const STATUS_VARIANTS = {
  healthy: "success",
  ready: "success",
  completed: "success",
  on_time: "success",
  present: "success",
  calibrated: "success",
  approved: "success",
  confirmed: "success",
  pass: "success",
  running: "accent",
  processing: "accent",
  analyzing: "accent",
  live: "accent",
  active: "accent",
  active_window: "accent",
  late: "warning",
  pending: "warning",
  pending_review: "warning",
  warning: "warning",
  uncertain: "warning",
  temporarily_uncertain: "warning",
  provisional: "warning",
  early_end: "warning",
  past_unmonitored: "warning",
  no_data: "danger",
  failed: "danger",
  error: "danger",
  unattended: "danger",
  blocked: "danger",
  fail: "danger",
  camera_failure: "danger",
};

export function statusBadgeHtml(status, label) {
  const key = String(status || "unknown").toLowerCase();
  const variant = STATUS_VARIANTS[key] || "neutral";
  const text = label || String(status || "unknown").replace(/_/g, " ");
  return `<span class="badge badge-${escapeHtml(variant)}"><span class="badge-dot"></span>${escapeHtml(text)}</span>`;
}

let toastIdCounter = 0;

export function showToast(message, type = "info", durationMs = 4500) {
  const stack = document.getElementById("cp-toast-stack");
  if (!stack) return;
  const id = `cp-toast-${++toastIdCounter}`;
  const el = document.createElement("div");
  el.id = id;
  el.className = `toast-item toast-item--${type}`;
  el.setAttribute("role", type === "error" ? "alert" : "status");
  el.innerHTML = `
    <span class="toast-item__msg">${escapeHtml(message)}</span>
    <button type="button" class="btn-icon" aria-label="Dismiss notification">&times;</button>
  `;
  el.querySelector("button").addEventListener("click", () => el.remove());
  stack.appendChild(el);
  while (stack.children.length > 5) {
    stack.firstElementChild.remove();
  }
  if (durationMs > 0) {
    window.setTimeout(() => el.remove(), durationMs);
  }
}

export function confirmDialog({
  title = "Confirm action",
  description = "",
  impact = "",
  confirmLabel = "Confirm",
  cancelLabel = "Cancel",
  danger = false,
  onConfirm = null,
}) {
  return new Promise((resolve) => {
    const backdrop = document.createElement("div");
    backdrop.className = "modal-backdrop";
    backdrop.setAttribute("role", "dialog");
    backdrop.setAttribute("aria-modal", "true");
    backdrop.setAttribute("aria-labelledby", "cp-confirm-title");
    backdrop.innerHTML = `
      <div class="modal-panel" style="max-width:460px;">
        <div class="modal-head">
          <h2 id="cp-confirm-title" style="margin:0;font-size:1rem;">${escapeHtml(title)}</h2>
          <button type="button" class="btn-icon" data-close aria-label="Close">&times;</button>
        </div>
        <div class="modal-body" style="display:grid;gap:12px;">
          ${description ? `<p style="margin:0;font-size:0.875rem;line-height:1.5;">${escapeHtml(description)}</p>` : ""}
          ${impact ? `<div class="notice-banner notice-banner--warning" style="font-size:0.8125rem;"><span>${escapeHtml(impact)}</span></div>` : ""}
          <div class="notice-banner notice-banner--error" data-err style="display:none;" role="alert"></div>
        </div>
        <div class="modal-foot">
          <button type="button" class="btn btn-ghost" data-cancel>${escapeHtml(cancelLabel)}</button>
          <button type="button" class="${danger ? "btn btn-danger" : "btn btn-primary"}" data-accept>${escapeHtml(confirmLabel)}</button>
        </div>
      </div>
    `;
    document.body.appendChild(backdrop);
    const cancelBtn = backdrop.querySelector("[data-cancel]");
    const acceptBtn = backdrop.querySelector("[data-accept]");
    const closeBtn = backdrop.querySelector("[data-close]");
    const errBox = backdrop.querySelector("[data-err]");
    let busy = false;

    const close = (val) => {
      if (busy) return;
      window.removeEventListener("keydown", onKey);
      backdrop.remove();
      resolve(val);
    };
    const onKey = (e) => {
      if (e.key === "Escape") close(false);
    };
    window.addEventListener("keydown", onKey);
    backdrop.addEventListener("click", (e) => {
      if (e.target === backdrop) close(false);
    });
    cancelBtn.addEventListener("click", () => close(false));
    closeBtn.addEventListener("click", () => close(false));
    acceptBtn.addEventListener("click", async () => {
      if (busy) return;
      if (typeof onConfirm === "function") {
        busy = true;
        acceptBtn.disabled = true;
        cancelBtn.disabled = true;
        acceptBtn.textContent = "Processing…";
        errBox.style.display = "none";
        try {
          const out = await onConfirm();
          busy = false;
          window.removeEventListener("keydown", onKey);
          backdrop.remove();
          resolve(out === undefined ? true : out);
        } catch (err) {
          busy = false;
          acceptBtn.disabled = false;
          cancelBtn.disabled = false;
          acceptBtn.textContent = confirmLabel;
          errBox.textContent = err?.message || "Action failed.";
          errBox.style.display = "flex";
        }
      } else {
        close(true);
      }
    });
    cancelBtn.focus();
  });
}

export function promptDialog({
  title = "Enter value",
  description = "",
  label = "Value",
  placeholder = "",
  initialValue = "",
  type = "text",
  confirmLabel = "Submit",
  cancelLabel = "Cancel",
  required = true,
  onSubmit = null,
}) {
  return new Promise((resolve) => {
    const backdrop = document.createElement("div");
    backdrop.className = "modal-backdrop";
    backdrop.setAttribute("role", "dialog");
    backdrop.setAttribute("aria-modal", "true");
    backdrop.setAttribute("aria-labelledby", "cp-input-title");
    backdrop.innerHTML = `
      <form class="modal-panel" style="max-width:440px;">
        <div class="modal-head">
          <h2 id="cp-input-title" style="margin:0;font-size:1rem;">${escapeHtml(title)}</h2>
          <button type="button" class="btn-icon" data-close aria-label="Close">&times;</button>
        </div>
        <div class="modal-body" style="display:grid;gap:12px;">
          ${description ? `<p style="margin:0;color:var(--muted);font-size:0.875rem;line-height:1.5;">${escapeHtml(description)}</p>` : ""}
          <div class="form-field">
            <label for="cp-input-field">${escapeHtml(label)}</label>
            <input id="cp-input-field" type="${escapeHtml(type)}" value="${escapeHtml(initialValue)}" placeholder="${escapeHtml(placeholder)}" />
          </div>
          <div class="notice-banner notice-banner--error" data-err style="display:none;" role="alert"></div>
        </div>
        <div class="modal-foot">
          <button type="button" class="btn btn-ghost" data-cancel>${escapeHtml(cancelLabel)}</button>
          <button type="submit" class="btn btn-primary" data-accept>${escapeHtml(confirmLabel)}</button>
        </div>
      </form>
    `;
    document.body.appendChild(backdrop);
    const form = backdrop.querySelector("form");
    const input = backdrop.querySelector("#cp-input-field");
    const cancelBtn = backdrop.querySelector("[data-cancel]");
    const acceptBtn = backdrop.querySelector("[data-accept]");
    const closeBtn = backdrop.querySelector("[data-close]");
    const errBox = backdrop.querySelector("[data-err]");
    let busy = false;

    const close = (val) => {
      if (busy) return;
      window.removeEventListener("keydown", onKey);
      backdrop.remove();
      resolve(val);
    };
    const onKey = (e) => {
      if (e.key === "Escape") close(null);
    };
    window.addEventListener("keydown", onKey);
    backdrop.addEventListener("click", (e) => {
      if (e.target === backdrop) close(null);
    });
    cancelBtn.addEventListener("click", () => close(null));
    closeBtn.addEventListener("click", () => close(null));
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      if (busy) return;
      const val = input.value;
      if (required && !val.trim()) {
        errBox.textContent = `${label} is required.`;
        errBox.style.display = "flex";
        return;
      }
      if (typeof onSubmit === "function") {
        busy = true;
        acceptBtn.disabled = true;
        cancelBtn.disabled = true;
        acceptBtn.textContent = "Submitting…";
        errBox.style.display = "none";
        try {
          await onSubmit(val);
          busy = false;
          window.removeEventListener("keydown", onKey);
          backdrop.remove();
          resolve(val);
        } catch (err) {
          busy = false;
          acceptBtn.disabled = false;
          cancelBtn.disabled = false;
          acceptBtn.textContent = confirmLabel;
          errBox.textContent = err?.message || "Request failed.";
          errBox.style.display = "flex";
        }
      } else {
        close(val);
      }
    });
    input.focus();
  });
}
