(() => {
  const lists = document.querySelectorAll("[data-live-search-list]");

  for (const list of lists) {
    const input = list.querySelector("[data-live-search-input]");
    const status = list.querySelector("[data-live-search-status]");
    const emptyMessage = list.querySelector("[data-live-search-empty]");
    const items = Array.from(list.querySelectorAll("[data-live-search-item]"));
    const filters = Array.from(list.querySelectorAll("[data-live-search-filter]"));
    const label = list.dataset.searchLabel;

    if (!(input instanceof HTMLInputElement)
        || !(status instanceof HTMLElement)
        || !(emptyMessage instanceof HTMLElement)
        || !label
        || filters.some((filter) => !(filter instanceof HTMLSelectElement)
          || !filter.dataset.liveSearchFilter)) {
      throw new Error("Directory search markup is incomplete.");
    }

    function filterItems() {
      const query = input.value.trim().toLocaleLowerCase();
      let visibleCount = 0;

      for (const item of items) {
        const searchableText = (item.dataset.search || "").toLocaleLowerCase();
        const matchesQuery = searchableText.includes(query);
        const matchesFilters = filters.every((filter) => {
          const value = filter.value.trim().toLocaleLowerCase();
          const field = filter.dataset.liveSearchFilter;
          return !value
            || (item.dataset[field] || "").toLocaleLowerCase() === value;
        });
        const isVisible = matchesQuery && matchesFilters;

        item.hidden = !isVisible;
        if (isVisible) visibleCount += 1;
      }

      emptyMessage.hidden = visibleCount > 0;
      status.textContent = `Showing ${visibleCount} of ${items.length} ${
        visibleCount === 1 ? label.slice(0, -1) : label
      }`;
    }

    input.addEventListener("input", filterItems);
    for (const filter of filters) {
      filter.addEventListener("change", filterItems);
    }
    filterItems();
  }
})();
