(() => {
  const input = document.getElementById("event-search");
  const dateFilter = document.getElementById("event-date-filter");
  const table = document.getElementById("events-table");
  const status = document.getElementById("event-search-status");
  const emptyRow = table && table.querySelector("[data-no-results]");

  if (!(input instanceof HTMLInputElement) || !(dateFilter instanceof HTMLSelectElement)
      || !(table instanceof HTMLTableElement)
      || !(status instanceof HTMLElement) || !(emptyRow instanceof HTMLTableRowElement)
      || !emptyRow.cells.length) {
    throw new Error("Event search markup is incomplete.");
  }

  const rows = Array.from(table.querySelectorAll("[data-event-row]"));
  const emptyMessage = emptyRow.cells[0];
  const now = new Date();
  const today = [
    now.getFullYear(),
    String(now.getMonth() + 1).padStart(2, "0"),
    String(now.getDate()).padStart(2, "0")
  ].join("-");

  function filterEvents() {
    const query = input.value.trim().toLowerCase();
    const dateFilterValue = dateFilter.value;
    let visibleCount = 0;

    for (const row of rows) {
      const eventDate = row.dataset.eventDate || "";
      const matchesSearch = (row.dataset.search || "").toLowerCase().includes(query);
      const matchesDate = dateFilterValue === "all"
        || (dateFilterValue === "upcoming" && eventDate >= today)
        || (dateFilterValue === "past" && eventDate < today);
      const matches = matchesSearch && matchesDate;
      row.hidden = !matches;
      if (matches) visibleCount += 1;
    }

    emptyRow.hidden = visibleCount > 0;
    if (rows.length === 0) {
      emptyMessage.textContent = "No events have been added yet.";
    } else {
      emptyMessage.textContent = "No events match your search or date filter.";
    }

    status.textContent = query || dateFilterValue !== "all"
      ? `Showing ${visibleCount} of ${rows.length} events`
      : `Showing all ${rows.length} events`;
  }

  input.addEventListener("input", filterEvents);
  dateFilter.addEventListener("change", filterEvents);
  filterEvents();
})();
