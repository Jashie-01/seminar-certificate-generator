(() => {
  const input = document.getElementById("delivery-search");
  const statusFilter = document.getElementById("delivery-status-filter");
  const seminarFilter = document.getElementById("delivery-seminar-filter");
  const dateFilter = document.getElementById("delivery-date-filter");
  const table = document.getElementById("delivery-log-table");
  const status = document.getElementById("delivery-search-status");
  const emptyRow = table && table.querySelector("[data-no-delivery-results]");

  if (!(input instanceof HTMLInputElement)
      || !(statusFilter instanceof HTMLSelectElement)
      || !(seminarFilter instanceof HTMLSelectElement)
      || !(dateFilter instanceof HTMLSelectElement)
      || !(table instanceof HTMLTableElement)
      || !(status instanceof HTMLElement)
      || !(emptyRow instanceof HTMLTableRowElement)
      || !emptyRow.cells.length) {
    throw new Error("Delivery log search markup is incomplete.");
  }

  const rows = Array.from(table.querySelectorAll("[data-delivery-row]"));
  const emptyMessage = emptyRow.cells[0];
  const today = new Date().toISOString().slice(0, 10);
  const sevenDaysAgo = new Date(Date.now() - 7 * 86400000).toISOString().slice(0, 10);
  const thirtyDaysAgo = new Date(Date.now() - 30 * 86400000).toISOString().slice(0, 10);

  function filterDeliveries() {
    const query = input.value.trim().toLocaleLowerCase();
    const selectedStatus = statusFilter.value;
    const selectedSeminar = seminarFilter.value;
    const selectedDate = dateFilter.value;
    let visibleCount = 0;

    for (const row of rows) {
      const deliveryDate = (row.dataset.sentAt || "").slice(0, 10);
      const matchesSearch = (row.dataset.search || "").toLocaleLowerCase().includes(query);
      const matchesStatus = !selectedStatus || row.dataset.status === selectedStatus;
      const matchesSeminar = !selectedSeminar
        || row.dataset.seminarId === selectedSeminar;
      const matchesDate = selectedDate === "all"
        || (selectedDate === "today" && deliveryDate === today)
        || (selectedDate === "last_7_days" && deliveryDate >= sevenDaysAgo)
        || (selectedDate === "last_30_days" && deliveryDate >= thirtyDaysAgo);
      const matches = matchesSearch && matchesStatus && matchesSeminar && matchesDate;
      row.hidden = !matches;
      if (matches) visibleCount += 1;
    }

    emptyRow.hidden = visibleCount > 0;
    emptyMessage.textContent = rows.length
      ? "No deliveries match your search or filters."
      : "No delivery records yet.";
    status.textContent = query || selectedStatus || selectedSeminar || selectedDate !== "all"
      ? `Showing ${visibleCount} of ${rows.length} records from the newest 100.`
      : `Showing all ${rows.length} records from the newest 100.`;
  }

  input.addEventListener("input", filterDeliveries);
  statusFilter.addEventListener("change", filterDeliveries);
  seminarFilter.addEventListener("change", filterDeliveries);
  dateFilter.addEventListener("change", filterDeliveries);
  filterDeliveries();
})();
