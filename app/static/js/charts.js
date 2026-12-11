(function () {
  "use strict";

  const PALETTE = {
    primary: "#2563eb",
    secondary: "#0284c7",
    slate: "#64748b",
    success: "#15803d",
    warning: "#b45309",
    danger: "#b91c1c",
    grid: "#e2e5e9",
    text: "#475569",
  };

  function commonOptions(yTitle) {
    return {
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: {
          position: "bottom",
          labels: {
            boxWidth: 10,
            boxHeight: 10,
            color: PALETTE.text,
            font: { size: 12, family: "Inter, system-ui, sans-serif" },
          },
        },
        tooltip: {
          backgroundColor: "#0f172a",
          padding: 10,
          cornerRadius: 6,
          titleFont: { size: 12 },
          bodyFont: { size: 12 },
        },
      },
      scales: {
        x: {
          grid: { display: false },
          ticks: { color: PALETTE.text, font: { size: 11 } },
        },
        y: {
          beginAtZero: true,
          ticks: { precision: 0, color: PALETTE.text, font: { size: 11 } },
          grid: { color: PALETTE.grid },
          title: {
            display: Boolean(yTitle),
            text: yTitle || "",
            color: PALETTE.text,
            font: { size: 11 },
          },
        },
      },
    };
  }

  // 1. Overview Dashboard Chart (fetched live from DB API)
  const dashCanvas = document.getElementById("dashboard-performance-chart");
  const dashEmpty = document.getElementById("dashboard-chart-empty");
  const dashWrap = document.getElementById("dashboard-chart-wrap");
  const rangeBtns = document.querySelectorAll("[data-dash-range]");
  let dashChart = null;

  async function loadDashboardChart(rangeKey) {
    if (!dashCanvas) return;
    try {
      const resp = await fetch(`/api/dashboard/performance?range=${encodeURIComponent(rangeKey)}`);
      if (!resp.ok) return;
      const payload = await resp.json();

      const hasData = Array.isArray(payload.labels) && payload.labels.length > 0;
      if (dashWrap) dashWrap.style.display = hasData ? "block" : "none";
      if (dashEmpty) dashEmpty.style.display = hasData ? "none" : "block";

      if (!hasData || typeof window.Chart === "undefined") {
        return;
      }

      if (dashChart) {
        dashChart.destroy();
      }
      dashChart = new window.Chart(dashCanvas.getContext("2d"), {
        type: "bar",
        data: {
          labels: payload.labels,
          datasets: [
            {
              label: "Delivered",
              data: payload.sent,
              backgroundColor: PALETTE.primary,
              borderRadius: 4,
              maxBarThickness: 28,
            },
            {
              label: "Est. Unique Opens",
              data: payload.unique_opens,
              backgroundColor: PALETTE.secondary,
              borderRadius: 4,
              maxBarThickness: 28,
            },
            {
              label: "Unique Clicks",
              data: payload.unique_clicks,
              backgroundColor: PALETTE.success,
              borderRadius: 4,
              maxBarThickness: 28,
            },
          ],
        },
        options: commonOptions("Recipients"),
      });
    } catch (_err) {
      // Fail quietly if offline
    }
  }

  if (dashCanvas) {
    rangeBtns.forEach((btn) => {
      btn.addEventListener("click", () => {
        const rangeKey = btn.getAttribute("data-dash-range") || "30d";
        rangeBtns.forEach((b) => {
          const active = b === btn;
          b.classList.toggle("btn-sl-primary", active);
          b.classList.toggle("btn-sl-secondary", !active);
        });
        loadDashboardChart(rangeKey);
      });
    });
    loadDashboardChart("30d");
  }

  // 2. Campaign Report Breakdown Chart
  const campCanvas = document.getElementById("campaign-breakdown-chart");
  if (campCanvas && typeof window.Chart !== "undefined") {
    try {
      const payload = JSON.parse(campCanvas.getAttribute("data-chart-payload") || "{}");
      if (Array.isArray(payload.labels) && Array.isArray(payload.values)) {
        new window.Chart(campCanvas.getContext("2d"), {
          type: "bar",
          data: {
            labels: payload.labels,
            datasets: [
              {
                label: "Recipients",
                data: payload.values,
                backgroundColor: [
                  PALETTE.primary,
                  PALETTE.secondary,
                  PALETTE.success,
                  PALETTE.danger,
                  PALETTE.slate,
                ],
                borderRadius: 4,
                maxBarThickness: 36,
              },
            ],
          },
          options: {
            ...commonOptions("Count"),
            plugins: {
              ...commonOptions("Count").plugins,
              legend: { display: false },
            },
          },
        });
      }
    } catch (_err) {
      // Ignore malformed payload
    }
  }
})();
