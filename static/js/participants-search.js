(() => {
  const input = document.getElementById("participant-search");
  const organizationFilter = document.getElementById("organization-filter");
  const table = document.getElementById("participants-table");
  const status = document.getElementById("participant-search-status");
  const emptyRow = table && table.querySelector("[data-no-participants]");

  if (!(input instanceof HTMLInputElement)
      || !(organizationFilter instanceof HTMLSelectElement)
      || !(table instanceof HTMLTableElement)
      || !(status instanceof HTMLElement)
      || !(emptyRow instanceof HTMLTableRowElement)
      || !emptyRow.cells.length) {
    throw new Error("Participant search markup is incomplete.");
  }

  const rows = Array.from(table.querySelectorAll("[data-participant-row]"));
  const emptyMessage = emptyRow.cells[0];
  const organizations = new Map();
  let hasNoOrganization = false;

  for (const row of rows) {
    const organization = (row.dataset.organization || "").trim();
    if (organization) {
      organizations.set(organization.toLocaleLowerCase(), organization);
    } else {
      hasNoOrganization = true;
    }
  }

  const sortedOrganizations = Array.from(organizations.entries())
    .sort((left, right) => left[1].localeCompare(right[1], undefined, { sensitivity: "base" }));

  for (const [key, organization] of sortedOrganizations) {
    organizationFilter.add(new Option(organization, `org:${key}`));
  }
  if (hasNoOrganization) {
    organizationFilter.add(new Option("No organization", "empty"));
  }

  function filterParticipants() {
    const query = input.value.trim().toLocaleLowerCase();
    const selectedOrganization = organizationFilter.value;
    let visibleCount = 0;

    for (const row of rows) {
      const organization = (row.dataset.organization || "").trim();
      const matchesSearch = (row.dataset.search || "").toLocaleLowerCase().includes(query);
      const matchesOrganization = selectedOrganization === ""
        || (selectedOrganization === "empty" && !organization)
        || selectedOrganization === `org:${organization.toLocaleLowerCase()}`;
      const matches = matchesSearch && matchesOrganization;
      row.hidden = !matches;
      if (matches) visibleCount += 1;
    }

    emptyRow.hidden = visibleCount > 0;
    emptyMessage.textContent = rows.length
      ? "No participants match your search or organization filter."
      : "No participants have been added yet.";
    status.textContent = query || selectedOrganization
      ? `Showing ${visibleCount} of ${rows.length} participants`
      : `Showing all ${rows.length} participants`;
  }

  input.addEventListener("input", filterParticipants);
  organizationFilter.addEventListener("change", filterParticipants);
  filterParticipants();
})();
