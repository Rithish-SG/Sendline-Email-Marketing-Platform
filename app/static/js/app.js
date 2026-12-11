(function () {
  "use strict";

  // Mobile sidebar drawer controls
  const sidebar = document.getElementById("app-sidebar");
  const backdrop = document.getElementById("sidebar-backdrop");
  const openBtn = document.getElementById("mobile-menu-open");
  const closeBtn = document.getElementById("mobile-menu-close");

  function setDrawerOpen(open) {
    if (!sidebar || !backdrop) return;
    sidebar.classList.toggle("is-open", open);
    backdrop.classList.toggle("is-open", open);
    if (openBtn) {
      openBtn.setAttribute("aria-expanded", open ? "true" : "false");
    }
  }

  if (openBtn) {
    openBtn.addEventListener("click", () => setDrawerOpen(true));
  }
  if (closeBtn) {
    closeBtn.addEventListener("click", () => setDrawerOpen(false));
  }
  if (backdrop) {
    backdrop.addEventListener("click", () => setDrawerOpen(false));
  }

  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      setDrawerOpen(false);
    }
  });

  // Dismissible alert banners
  document.querySelectorAll("[data-dismiss-alert]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const alertEl = btn.closest(".alert-sl");
      if (alertEl) alertEl.remove();
    });
  });

  // Prevent accidental double submissions with explicit loading label
  document.querySelectorAll("form[data-submit-loading]").forEach((form) => {
    form.addEventListener("submit", () => {
      const submitBtn = form.querySelector('button[type="submit"]');
      if (!submitBtn) return;
      const loadingLabel = form.getAttribute("data-submit-loading") || "Saving...";
      submitBtn.dataset.originalText = submitBtn.textContent;
      submitBtn.textContent = loadingLabel;
      submitBtn.disabled = true;
    });
  });

  // Explicit confirmation prompt for destructive form submissions
  document.querySelectorAll("form[data-confirm]").forEach((form) => {
    form.addEventListener("submit", (event) => {
      const msg = form.getAttribute("data-confirm");
      if (msg && !window.confirm(msg)) {
        event.preventDefault();
      }
    });
  });
})();
