(function () {
  "use strict";

  // === State ===
  var allTickets = [];
  var currentFilter = { tier: "all", org: "", search: "" };
  var selectedTicketId = null;

  // === DOM refs ===
  var fetchBtn = document.getElementById("fetch-btn");
  var lastFetchEl = document.getElementById("last-fetch");
  var statTotal = document.getElementById("stat-total");
  var statTier1 = document.getElementById("stat-tier1");
  var statTier2 = document.getElementById("stat-tier2");
  var ticketBody = document.getElementById("ticket-body");
  var mainContent = document.getElementById("main-content");
  var sidePanel = document.getElementById("side-panel");
  var panelResizer = document.getElementById("panel-resizer");
  var panelTitle = document.getElementById("panel-title");
  var panelBody = document.getElementById("panel-body");
  var panelClose = document.getElementById("panel-close");
  var orgFilter = document.getElementById("org-filter");
  var searchInput = document.getElementById("search-input");
  var loadingOverlay = document.getElementById("loading-overlay");
  var loadingText = document.getElementById("loading-text");

  // === DOM helpers ===
  function el(tag, attrs, children) {
    var node = document.createElement(tag);
    if (attrs) {
      Object.keys(attrs).forEach(function (key) {
        if (key === "className") {
          node.className = attrs[key];
        } else if (key === "textContent") {
          node.textContent = attrs[key];
        } else {
          node.setAttribute(key, attrs[key]);
        }
      });
    }
    if (children) {
      var items = Array.isArray(children) ? children : [children];
      items.forEach(function (child) {
        if (child == null) return;
        if (typeof child === "string") {
          node.appendChild(document.createTextNode(child));
        } else {
          node.appendChild(child);
        }
      });
    }
    return node;
  }

  // === API helpers ===
  async function api(url, options) {
    var resp = await fetch(url, options || {});
    if (!resp.ok) {
      var body = await resp.text();
      throw new Error("API error " + resp.status + ": " + body);
    }
    return resp.json();
  }

  // === Loading ===
  function showLoading(text) {
    loadingText.textContent = text;
    loadingOverlay.style.display = "flex";
  }

  function hideLoading() {
    loadingOverlay.style.display = "none";
  }

  // === Stats ===
  function updateStats(data) {
    statTotal.textContent = "Total: " + (data.total || 0);
    statTier1.textContent = "Tier 1: " + (data.tier1_count || 0);
    statTier2.textContent = "Tier 2: " + (data.tier2_count || 0);
  }

  function updateLastFetch(timestamp) {
    if (!timestamp) {
      lastFetchEl.textContent = "Last fetch: Never";
      return;
    }
    var date = new Date(timestamp);
    lastFetchEl.textContent = "Last fetch: " + date.toLocaleString();
  }

  // === Org dropdown ===
  function populateOrgFilter(tickets) {
    var seen = {};
    var orgs = [];
    tickets.forEach(function (t) {
      if (t.organization && !seen[t.organization]) {
        seen[t.organization] = true;
        orgs.push(t.organization);
      }
    });
    orgs.sort();

    while (orgFilter.options.length > 1) {
      orgFilter.remove(1);
    }
    orgs.forEach(function (org) {
      var option = document.createElement("option");
      option.value = org;
      option.textContent = org;
      orgFilter.appendChild(option);
    });
  }

  // === Filtering ===
  function getFilteredTickets() {
    return allTickets.filter(function (t) {
      if (currentFilter.tier !== "all" && String(t.tier) !== String(currentFilter.tier)) {
        return false;
      }
      if (currentFilter.org && t.organization !== currentFilter.org) {
        return false;
      }
      if (currentFilter.search) {
        var q = currentFilter.search.toLowerCase();
        var inSubject = t.subject && t.subject.toLowerCase().indexOf(q) !== -1;
        var inOrg = t.organization && t.organization.toLowerCase().indexOf(q) !== -1;
        if (!inSubject && !inOrg) return false;
      }
      return true;
    });
  }

  // === Render table ===
  function renderTickets() {
    while (ticketBody.firstChild) {
      ticketBody.removeChild(ticketBody.firstChild);
    }

    var filtered = getFilteredTickets();

    if (filtered.length === 0) {
      var emptyRow = el("tr", { className: "empty-row" }, [
        el("td", { colspan: "6" }, [
          allTickets.length === 0
            ? 'Click "Fetch Tickets" to load tickets from Zendesk'
            : "No tickets match the current filters",
        ]),
      ]);
      ticketBody.appendChild(emptyRow);
      return;
    }

    filtered.forEach(function (ticket) {
      var row = document.createElement("tr");
      if (ticket.tier) row.classList.add("tier-" + ticket.tier);
      if (ticket.id === selectedTicketId) row.classList.add("selected");

      // ID
      row.appendChild(el("td", null, ["#" + ticket.zendesk_id]));

      // Organization
      row.appendChild(el("td", null, [ticket.organization || "\u2014"]));

      // Subject
      row.appendChild(el("td", null, [ticket.subject || "\u2014"]));

      // Tier badge
      var tierCell = document.createElement("td");
      if (ticket.tier) {
        tierCell.appendChild(
          el("span", { className: "tier-badge tier-" + ticket.tier }, ["T" + ticket.tier])
        );
      } else {
        tierCell.textContent = "\u2014";
      }
      row.appendChild(tierCell);

      // Issue type
      row.appendChild(el("td", null, [ticket.issue_type || "\u2014"]));

      // Status badge
      var statusCell = document.createElement("td");
      statusCell.appendChild(
        el("span", { className: "status-badge " + (ticket.status || "") }, [ticket.status || "\u2014"])
      );
      row.appendChild(statusCell);

      row.addEventListener("click", function () {
        selectTicket(ticket.id);
      });

      ticketBody.appendChild(row);
    });
  }

  var PANEL_WIDTH_KEY = "supportAssist.detailPanelWidth";

  function clampDetailPanelWidth(px) {
    var max = Math.min(900, Math.max(380, window.innerWidth - 300));
    return Math.min(max, Math.max(360, px));
  }

  function applyStoredPanelWidth() {
    var raw = localStorage.getItem(PANEL_WIDTH_KEY);
    if (raw == null) return;
    var n = parseInt(raw, 10);
    if (isNaN(n)) return;
    sidePanel.style.setProperty("--panel-width", clampDetailPanelWidth(n) + "px");
  }

  function reclampPanelOnResize() {
    if (!sidePanel.classList.contains("open")) return;
    var w = sidePanel.getBoundingClientRect().width;
    var c = clampDetailPanelWidth(w);
    if (Math.abs(c - w) > 1) {
      sidePanel.style.setProperty("--panel-width", Math.round(c) + "px");
      localStorage.setItem(PANEL_WIDTH_KEY, String(Math.round(c)));
    }
  }

  function setupPanelResizer() {
    var dragging = false;
    var dragStartX = 0;
    var dragStartW = 0;

    function onMove(e) {
      if (!dragging) return;
      var nw = clampDetailPanelWidth(dragStartW + (dragStartX - e.clientX));
      sidePanel.style.setProperty("--panel-width", nw + "px");
    }

    function onUp() {
      if (!dragging) return;
      dragging = false;
      panelResizer.classList.remove("is-dragging");
      mainContent.classList.remove("panel-resizing");
      document.body.style.userSelect = "";
      var w = Math.round(sidePanel.getBoundingClientRect().width);
      localStorage.setItem(PANEL_WIDTH_KEY, String(w));
      document.removeEventListener("mousemove", onMove);
      document.removeEventListener("mouseup", onUp);
    }

    panelResizer.addEventListener("mousedown", function (e) {
      if (!sidePanel.classList.contains("open")) return;
      e.preventDefault();
      dragging = true;
      dragStartX = e.clientX;
      dragStartW = sidePanel.getBoundingClientRect().width;
      panelResizer.classList.add("is-dragging");
      mainContent.classList.add("panel-resizing");
      document.body.style.userSelect = "none";
      document.addEventListener("mousemove", onMove);
      document.addEventListener("mouseup", onUp);
    });
  }

  // === Side panel ===
  function showPanelSkeleton(ticket) {
    selectedTicketId = ticket.id;
    panelTitle.textContent = "Ticket #" + ticket.zendesk_id;

    while (panelBody.firstChild) {
      panelBody.removeChild(panelBody.firstChild);
    }

    var container = document.createElement("div");
    container.appendChild(el("div", { className: "skeleton medium" }));
    container.appendChild(el("div", { className: "skeleton short" }));
    container.appendChild(el("div", { className: "skeleton wide" }));
    panelBody.appendChild(container);
    mainContent.classList.add("detail-panel-open");
    sidePanel.classList.add("open");
    applyStoredPanelWidth();
  }

  function renderPanel(data) {
    var ticket = data.ticket;
    panelTitle.textContent = "Ticket #" + ticket.zendesk_id;

    while (panelBody.firstChild) {
      panelBody.removeChild(panelBody.firstChild);
    }

    // Meta tags
    var metaDiv = el("div", { className: "panel-meta" });
    if (ticket.organization) {
      metaDiv.appendChild(el("span", { className: "meta-tag" }, [ticket.organization]));
    }
    if (ticket.managed_by) {
      metaDiv.appendChild(
        el("span", { className: "meta-tag " + ticket.managed_by }, ["Managed by: " + ticket.managed_by])
      );
    }
    if (ticket.ehr) {
      metaDiv.appendChild(el("span", { className: "meta-tag" }, ["EHR: " + ticket.ehr]));
    }
    if (ticket.status) {
      metaDiv.appendChild(
        el("span", { className: "status-badge " + ticket.status }, [ticket.status])
      );
    }
    panelBody.appendChild(metaDiv);

    // Summary
    if (ticket.summary) {
      var summarySection = el("div", { className: "panel-section" });
      summarySection.appendChild(el("div", { className: "panel-section-title" }, ["Summary"]));
      summarySection.appendChild(el("p", { className: "panel-summary" }, [ticket.summary]));
      panelBody.appendChild(summarySection);
    }

    // AI Response
    if (ticket.ai_response) {
      var responseSection = el("div", { className: "panel-section" });
      responseSection.appendChild(
        el("div", { className: "panel-section-title" }, ["AI Drafted Response"])
      );

      var responseBox = el("div", { className: "ai-response-box" });

      var copyBtn = el("button", { className: "copy-btn" }, ["Copy"]);
      copyBtn.addEventListener("click", function () {
        var text = ticket.ai_response.drafted_response;
        if (navigator.clipboard && navigator.clipboard.writeText) {
          navigator.clipboard.writeText(text).then(function () {
            copyBtn.textContent = "Copied!";
            setTimeout(function () { copyBtn.textContent = "Copy"; }, 2000);
          });
        } else {
          // Fallback for older browsers
          var ta = document.createElement("textarea");
          ta.value = text;
          ta.style.position = "fixed";
          ta.style.opacity = "0";
          document.body.appendChild(ta);
          ta.select();
          document.execCommand("copy");
          document.body.removeChild(ta);
          copyBtn.textContent = "Copied!";
          setTimeout(function () { copyBtn.textContent = "Copy"; }, 2000);
        }
      });
      responseBox.appendChild(copyBtn);

      responseBox.appendChild(
        el("div", { className: "ai-response-text" }, [ticket.ai_response.drafted_response])
      );
      responseSection.appendChild(responseBox);
      panelBody.appendChild(responseSection);

      // Suggested steps
      var steps = ticket.ai_response.suggested_steps;
      if (steps && steps.length > 0) {
        var stepsSection = el("div", { className: "panel-section" });
        stepsSection.appendChild(
          el("div", { className: "panel-section-title" }, ["Suggested Next Steps"])
        );

        var stepsList = el("ul", { className: "steps-list" });
        steps.forEach(function (step, idx) {
          var li = el("li", { "data-step": String(idx + 1) }, [step]);
          stepsList.appendChild(li);
        });
        stepsSection.appendChild(stepsList);
        panelBody.appendChild(stepsSection);
      }
    }

    // Zendesk link
    if (ticket.zendesk_url) {
      var link = el("a", {
        className: "zendesk-link",
        href: ticket.zendesk_url,
        target: "_blank",
        rel: "noopener noreferrer",
      }, ["Open in Zendesk \u2197"]);
      panelBody.appendChild(link);
    }
  }

  async function selectTicket(id) {
    var ticket = allTickets.find(function (t) { return t.id === id; });
    if (!ticket) return;

    showPanelSkeleton(ticket);
    renderTickets(); // re-render to show selection highlight

    try {
      var data = await api("/api/tickets/" + id);
      renderPanel(data);
    } catch (err) {
      while (panelBody.firstChild) {
        panelBody.removeChild(panelBody.firstChild);
      }
      panelBody.appendChild(
        el("p", { className: "panel-placeholder" }, ["Error loading ticket details."])
      );
    }
  }

  // === Fetch tickets ===
  async function fetchTickets() {
    fetchBtn.disabled = true;
    showLoading("Fetching tickets from Zendesk...");
    try {
      var data = await api("/api/tickets/fetch", { method: "POST" });
      updateStats(data);
      await loadTickets();
      updateLastFetch(new Date().toISOString());
    } catch (err) {
      alert("Error fetching tickets: " + (err.message || "Unknown error"));
    } finally {
      hideLoading();
      fetchBtn.disabled = false;
    }
  }

  async function loadTickets() {
    try {
      var data = await api("/api/tickets");
      allTickets = data.tickets || [];
      updateStats(data);
      populateOrgFilter(allTickets);
      renderTickets();
    } catch (err) {
      console.error("Error loading tickets:", err);
    }
  }

  async function loadStatus() {
    try {
      var data = await api("/api/status");
      updateStats(data);
      updateLastFetch(data.last_fetch);
    } catch (err) {
      console.error("Error loading status:", err);
    }
  }

  // === Sorting ===
  var sortState = { column: "updated_at", order: "desc" };

  function sortTickets(column) {
    if (sortState.column === column) {
      sortState.order = sortState.order === "asc" ? "desc" : "asc";
    } else {
      sortState.column = column;
      sortState.order = "asc";
    }

    allTickets.sort(function (a, b) {
      var valA = a[sortState.column] || "";
      var valB = b[sortState.column] || "";
      if (valA < valB) return sortState.order === "asc" ? -1 : 1;
      if (valA > valB) return sortState.order === "asc" ? 1 : -1;
      return 0;
    });

    renderTickets();
  }

  // === Debounce ===
  function debounce(fn, delay) {
    var timer;
    return function () {
      var args = arguments;
      var ctx = this;
      clearTimeout(timer);
      timer = setTimeout(function () { fn.apply(ctx, args); }, delay);
    };
  }

  // === Event listeners ===
  fetchBtn.addEventListener("click", fetchTickets);

  panelClose.addEventListener("click", function () {
    sidePanel.classList.remove("open");
    mainContent.classList.remove("detail-panel-open");
    selectedTicketId = null;
    renderTickets();
  });

  document.querySelectorAll(".tier-btn").forEach(function (btn) {
    btn.addEventListener("click", function () {
      document.querySelectorAll(".tier-btn").forEach(function (b) { b.classList.remove("active"); });
      btn.classList.add("active");
      currentFilter.tier = btn.getAttribute("data-tier");
      renderTickets();
    });
  });

  orgFilter.addEventListener("change", function () {
    currentFilter.org = orgFilter.value;
    renderTickets();
  });

  searchInput.addEventListener("input", debounce(function () {
    currentFilter.search = searchInput.value;
    renderTickets();
  }, 250));

  document.querySelectorAll(".ticket-table th[data-sort]").forEach(function (th) {
    th.addEventListener("click", function () { sortTickets(th.getAttribute("data-sort")); });
  });

  // === Init ===
  applyStoredPanelWidth();
  setupPanelResizer();
  window.addEventListener("resize", debounce(reclampPanelOnResize, 150));

  loadStatus();
  loadTickets();
})();
