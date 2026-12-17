/**
 * Shared UI helpers: XSS-safe HTML escaping, loading banner, toasts, and confirmation modal.
 */

export function escapeHtml(value) {
  if (value === null || value === undefined) return "";
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

export function formatBytes(bytes) {
  if (!bytes && bytes !== 0) return "0 B";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function formatDateTime(isoString) {
  if (!isoString) return "-";
  const date = new Date(isoString);
  return Number.isNaN(date.getTime()) ? isoString : date.toLocaleString();
}

export function statusBadgeHtml(status) {
  const map = {
    uploaded: "badge-neutral",
    mapped: "badge-info",
    analyzed: "badge-warning",
    cleaned: "badge-success",
  };
  const cls = map[status] || "badge-neutral";
  return `<span class="badge ${cls}">${escapeHtml(status)}</span>`;
}

export function setLoading(isLoading, message = "Processing request...") {
  const banner = document.getElementById("loading-banner");
  const textEl = document.getElementById("loading-text");
  if (!banner || !textEl) return;
  textEl.textContent = message;
  banner.classList.toggle("hidden", !isLoading);
}

export function showToast(message, type = "info") {
  const container = document.getElementById("toast-container");
  if (!container) return;

  const toast = document.createElement("div");
  toast.className = `toast ${type === "success" ? "toast-success" : type === "error" ? "toast-error" : ""}`;
  toast.textContent = message;
  container.appendChild(toast);

  setTimeout(() => {
    toast.remove();
  }, 3800);
}

export function confirmDialog({ title, message, confirmLabel = "Confirm", danger = false }) {
  return new Promise((resolve) => {
    const modal = document.getElementById("confirm-modal");
    const titleEl = document.getElementById("confirm-modal-title");
    const msgEl = document.getElementById("confirm-modal-message");
    const okBtn = document.getElementById("confirm-modal-ok");
    const cancelBtn = document.getElementById("confirm-modal-cancel");

    titleEl.textContent = title;
    msgEl.textContent = message;
    okBtn.textContent = confirmLabel;
    okBtn.className = `btn ${danger ? "btn-danger" : "btn-primary"}`;
    modal.classList.remove("hidden");

    const cleanup = (result) => {
      modal.classList.add("hidden");
      okBtn.removeEventListener("click", onOk);
      cancelBtn.removeEventListener("click", onCancel);
      resolve(result);
    };

    const onOk = () => cleanup(true);
    const onCancel = () => cleanup(false);

    okBtn.addEventListener("click", onOk);
    cancelBtn.addEventListener("click", onCancel);
  });
}

export function renderNoDatasetEmptyState(container, onGoUpload) {
  container.innerHTML = `
    <div class="empty-state">
      <h3>No dataset selected</h3>
      <p>Upload a customer CSV file first to inspect rows, map schema fields, run quality checks, and clean records.</p>
      <button class="btn btn-primary" type="button" id="empty-go-upload">Upload CSV Dataset</button>
    </div>
  `;
  container.querySelector("#empty-go-upload")?.addEventListener("click", onGoUpload);
}

