export function StatusBadge({ status, label }) {
  const raw = String(status || "unknown").toLowerCase();
  let tone = "";
  if (
    raw.includes("ready") ||
    raw.includes("connected") ||
    raw.includes("on_time") ||
    raw.includes("completed") ||
    raw.includes("calibrated") ||
    raw.includes("confirmed") ||
    raw === "yes" ||
    raw === "healthy" ||
    raw === "valid"
  ) {
    tone = "badge-success";
  } else if (
    raw.includes("late") ||
    raw.includes("provisional") ||
    raw.includes("pending") ||
    raw.includes("running") ||
    raw.includes("early") ||
    raw.includes("candidate")
  ) {
    tone = "badge-warning";
  } else if (
    raw.includes("unattended") ||
    raw.includes("below") ||
    raw.includes("error") ||
    raw.includes("failed") ||
    raw.includes("violation") ||
    raw === "no" ||
    raw === "denied"
  ) {
    tone = "badge-danger";
  } else if (raw.includes("uncertain") || raw.includes("no_data") || raw.includes("unknown")) {
    tone = "badge-uncertain";
  } else if (raw.includes("active") || raw.includes("upcoming") || raw.includes("person")) {
    tone = "badge-info";
  }

  return <span className={`badge ${tone}`}>{label || String(status || "—").replace(/_/g, " ")}</span>;
}

export function formatTime(iso) {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return String(iso);
  return d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

export function formatDateTime(iso) {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return String(iso);
  return d.toLocaleString([], {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function formatDuration(seconds) {
  if (seconds === null || seconds === undefined || Number.isNaN(Number(seconds))) return "—";
  const s = Math.max(0, Math.round(Number(seconds)));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const rem = s % 60;
  if (h > 0) return `${h}h ${String(m).padStart(2, "0")}m`;
  if (m > 0) return `${m}m ${String(rem).padStart(2, "0")}s`;
  return `${rem}s`;
}
