(function () {
  "use strict";
  // ---- Dropdownlar ----
  document.addEventListener("click", function (e) {
    var t = e.target.closest("[data-toggle]");
    document.querySelectorAll(".dropdown.open").forEach(function (d) {
      if (!t || d !== t.parentElement) d.classList.remove("open");
    });
    if (t) { e.preventDefault(); t.parentElement.classList.toggle("open"); }
  });

  // ---- Ctrl+K -> qidiruv ----
  document.addEventListener("keydown", function (e) {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
      e.preventDefault();
      var s = document.getElementById("gsearch");
      if (s) { s.focus(); s.select(); }
    }
    if (e.key === "Escape") document.querySelectorAll(".modal-bg.open").forEach(function (m) { m.classList.remove("open"); });
  });

  // ---- Select o'zgarganda formani yuborish ----
  document.querySelectorAll("[data-autosubmit]").forEach(function (el) {
    el.addEventListener("change", function () { el.form.submit(); });
  });

  // ---- O'chirishni tasdiqlash oynasi ----
  var modal = document.getElementById("confirmModal");
  document.addEventListener("click", function (e) {
    var b = e.target.closest("[data-confirm]");
    if (b) {
      e.preventDefault();
      document.getElementById("confirmForm").action = b.getAttribute("data-confirm");
      document.getElementById("confirmText").textContent = b.getAttribute("data-text") || "Ushbu yozuv butunlay o'chiriladi.";
      modal.classList.add("open");
    }
    if (e.target.closest("[data-close]") || e.target === modal) modal.classList.remove("open");
  });

  // ---- Yon panel: yig'ish (kompyuter) / ochish (telefon) ----
  var html = document.documentElement;
  function navToggle() {
    if (window.innerWidth <= 760) { html.classList.toggle("nav-ochiq"); return; }
    var y = html.classList.toggle("nav-yopiq");
    try { localStorage.setItem("ub-nav", y ? "yopiq" : "ochiq"); } catch (e) {}
    setTimeout(function () { window.dispatchEvent(new Event("resize")); }, 50);
  }
  ["navToggle", "navCollapse"].forEach(function (id) { var b = document.getElementById(id); if (b) b.addEventListener("click", navToggle); });
  var shade = document.getElementById("navShade");
  if (shade) shade.addEventListener("click", function () { html.classList.remove("nav-ochiq"); });

  // ---- Menyu guruhlarini yig'ish (holat eslab qolinadi; faol sahifa guruhi doim ochiq) ----
  var yopiqlar = {};
  try { yopiqlar = JSON.parse(localStorage.getItem("ub-nav-grp") || "{}"); } catch (e) {}
  document.querySelectorAll(".nav-group").forEach(function (g) {
    var k = g.dataset.grp;
    if (yopiqlar[k] && !g.querySelector("a.active")) g.classList.add("yopiq");
    g.querySelector("button").addEventListener("click", function () {
      yopiqlar[k] = g.classList.toggle("yopiq");
      try { localStorage.setItem("ub-nav-grp", JSON.stringify(yopiqlar)); } catch (e) {}
    });
  });

  // ---- Yorug' / qorong'i rejim ----
  function setTheme(t) {
    document.documentElement.setAttribute("data-theme", t);
    try { localStorage.setItem("ub-theme", t); } catch (e) {}
    if (window.Chart) {
      Chart.defaults.color = t === "dark" ? "#c9d4e8" : "#1c2740";
      Object.values(Chart.instances || {}).forEach(function (c) {
        Object.values(c.options.scales || {}).forEach(function (sc) { if (sc.grid && sc.grid.color) sc.grid.color = t === "dark" ? "#22304b" : "#e6ebf3"; });
        c.update("none");
      });
    }
    document.querySelectorAll("[data-theme-btn]").forEach(function (b) { b.classList.toggle("on", b.getAttribute("data-theme-btn") === t); });
  }
  window.UBsetTheme = setTheme;
  var tb = document.getElementById("themeToggle");
  if (tb) tb.addEventListener("click", function () {
    setTheme(document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark");
  });
  document.querySelectorAll("[data-theme-btn]").forEach(function (b) {
    b.classList.toggle("on", b.getAttribute("data-theme-btn") === document.documentElement.getAttribute("data-theme"));
    b.addEventListener("click", function (e) { e.preventDefault(); setTheme(b.getAttribute("data-theme-btn")); });
  });

  // ---- Grafiklar ----
  if (!window.Chart) return;
  Chart.defaults.font.family = '"Inter", system-ui, sans-serif';
  Chart.defaults.font.size = 13;
  var DARK = document.documentElement.getAttribute("data-theme") === "dark";
  Chart.defaults.color = DARK ? "#c9d4e8" : "#1c2740";
  Chart.defaults.plugins.legend.display = false;
  Chart.defaults.plugins.tooltip.backgroundColor = "#13284f";
  Chart.defaults.plugins.tooltip.padding = 10;
  Chart.defaults.plugins.tooltip.cornerRadius = 8;
  Chart.defaults.maintainAspectRatio = false;

  var fmt = function (n) { return String(Math.round(n)).replace(/\B(?=(\d{3})+(?!\d))/g, " "); };
  var pct = function (v, total) { return (v * 100 / total).toFixed(1).replace(".", ",") + "%"; };

  function roundRect(ctx, x, y, w, h, r) {
    ctx.beginPath(); ctx.moveTo(x + r, y); ctx.arcTo(x + w, y, x + w, y + h, r); ctx.arcTo(x + w, y + h, x, y + h, r);
    ctx.arcTo(x, y + h, x, y, r); ctx.arcTo(x, y, x + w, y, r); ctx.closePath();
  }

  // Nuqta/ustun ustiga qiymat yozish
  var valueLabels = {
    id: "valueLabels",
    afterDatasetsDraw: function (chart, args, opts) {
      if (!opts || !opts.enabled) return;
      var ctx = chart.ctx, meta = chart.getDatasetMeta(0), data = chart.data.datasets[0].data;
      ctx.save();
      ctx.font = "600 " + (opts.size || 14) + "px Inter, sans-serif";
      ctx.textAlign = "center"; ctx.textBaseline = "middle";
      meta.data.forEach(function (el, i) {
        var txt = opts.dec ? Number(data[i]).toFixed(opts.dec) : fmt(data[i]), x = el.x, y = el.y;
        if (opts.pill) {
          var last = i === data.length - 1, w = ctx.measureText(txt).width + 18, h = 24, py = y - 26;
          if (last) {
            ctx.fillStyle = "#1d66e0"; roundRect(ctx, x - w / 2, py - h / 2, w, h, 5); ctx.fill();
            ctx.beginPath(); ctx.moveTo(x - 5, py + h / 2); ctx.lineTo(x + 5, py + h / 2); ctx.lineTo(x, py + h / 2 + 5); ctx.fill();
            ctx.fillStyle = "#fff";
          } else {
            ctx.fillStyle = "rgba(255,255,255,.95)"; ctx.shadowColor = "rgba(16,40,90,.15)"; ctx.shadowBlur = 4;
            roundRect(ctx, x - w / 2, py - h / 2, w, h, 5); ctx.fill(); ctx.shadowBlur = 0;
            ctx.fillStyle = "#1c2740";
          }
          ctx.fillText(txt, x, py);
        } else {
          ctx.fillStyle = Chart.defaults.color;
          ctx.fillText(txt, x, y - 12);
        }
      });
      ctx.restore();
    }
  };

  // Halqa ichiga foiz yozish
  var arcLabels = {
    id: "arcLabels",
    afterDatasetsDraw: function (chart, args, opts) {
      if (!opts || !opts.enabled) return;
      var ctx = chart.ctx, ds = chart.data.datasets[0], meta = chart.getDatasetMeta(0);
      var total = ds.data.reduce(function (a, b) { return a + b; }, 0);
      ctx.save(); ctx.textAlign = "center"; ctx.textBaseline = "middle";
      ctx.font = "600 " + (opts.size || 15) + "px Inter, sans-serif";
      meta.data.forEach(function (arc, i) {
        if (!total || ds.data[i] / total < 0.04) return;
        var p = arc.tooltipPosition();
        ctx.fillStyle = (opts.dark || []).indexOf(i) >= 0 ? "#123060" : "#fff";
        ctx.fillText(pct(ds.data[i], total), p.x, p.y);
      });
      ctx.restore();
    }
  };

  window.UB = {
    donut: function (id, labels, data, colors, o) {
      o = o || {};
      return new Chart(document.getElementById(id), {
        type: "doughnut",
        data: { labels: labels, datasets: [{ data: data, backgroundColor: colors, borderWidth: o.border || 0, borderColor: "#fff", hoverOffset: 4 }] },
        options: {
          cutout: o.cutout != null ? o.cutout : "56%", rotation: o.rotation || 0,
          plugins: { arcLabels: { enabled: o.labels !== false, dark: o.dark, size: o.labelSize },
            tooltip: { callbacks: { label: function (c) { return " " + c.label + ": " + fmt(c.raw); } } } }
        },
        plugins: [arcLabels]
      });
    },
    line: function (id, labels, data, o) {
      o = o || {};
      var el = document.getElementById(id), ctx = el.getContext("2d");
      var g = ctx.createLinearGradient(0, 0, 0, el.parentElement.clientHeight || 220);
      g.addColorStop(0, "rgba(59,130,246,.35)"); g.addColorStop(1, "rgba(59,130,246,.03)");
      return new Chart(el, {
        type: "line",
        data: { labels: labels, datasets: [{ data: data, borderColor: "#1d66e0", borderWidth: 2.5, backgroundColor: g, fill: true,
          pointRadius: 5, pointBackgroundColor: "#1d66e0", pointBorderColor: "#fff", pointBorderWidth: 2, tension: 0 }] },
        options: {
          layout: { padding: { top: 36, right: 18, left: 4 } },
          scales: {
            x: { offset: true, grid: { display: false }, border: { color: "#c9d3e2" }, ticks: { font: { size: o.xSize || 13 }, maxRotation: 0, autoSkip: false } },
            y: { min: o.min, max: o.max, ticks: { stepSize: o.step, callback: fmt }, grid: { color: DARK ? "#22304b" : "#e6ebf3", borderDash: [4, 4] }, border: { display: false } }
          },
          plugins: { valueLabels: { enabled: true, pill: true } }
        },
        plugins: [valueLabels]
      });
    },
    bar: function (id, labels, data, colors, o) {
      o = o || {};
      return new Chart(document.getElementById(id), {
        type: "bar",
        data: { labels: labels.map(function (l) { return typeof l === "string" && l.indexOf(" ") > 0 && o.split !== false ? l.split(" ") : l; }), datasets: [{ data: data, backgroundColor: colors, borderRadius: { topLeft: 4, topRight: 4 }, barPercentage: o.barPct || 0.78, categoryPercentage: 0.9 }] },
        options: {
          layout: { padding: { top: 24 } },
          scales: {
            x: { grid: { display: false }, border: { color: "#c9d3e2" }, ticks: { font: { size: o.xSize || 12.5 }, autoSkip: false, maxRotation: 0 } },
            y: { min: 0, max: o.max, ticks: { stepSize: o.step, callback: fmt }, grid: { color: DARK ? "#22304b" : "#e6ebf3", borderDash: [4, 4] }, border: { display: false } }
          },
          plugins: { valueLabels: { enabled: true, size: o.labelSize || 13.5, dec: o.dec } }
        },
        plugins: [valueLabels]
      });
    },
    niceMax: function (v, step) { return Math.ceil(v * 1.12 / step) * step; }
  };
})();
