(() => {
  const file = document.getElementById("file");
  const formatButton = document.getElementById("format-csv");
  const results = document.getElementById("formatter-results");
  const summary = document.getElementById("formatter-summary");
  const changes = document.getElementById("formatter-changes");
  const downloadButton = document.getElementById("download-formatted-csv");
  const useButton = document.getElementById("use-formatted-csv");
  const form = document.getElementById("generator-form");

  if (!(file instanceof HTMLInputElement)
      || !(formatButton instanceof HTMLButtonElement)
      || !(results instanceof HTMLElement)
      || !(summary instanceof HTMLElement)
      || !(changes instanceof HTMLUListElement)
      || !(downloadButton instanceof HTMLButtonElement)
      || !(useButton instanceof HTMLButtonElement)
      || !(form instanceof HTMLFormElement)) {
    throw new Error("CSV formatter markup is incomplete.");
  }

  let cleanedCsv = "";

  function showError(message) {
    summary.textContent = message;
    summary.classList.add("csv-formatter-message");
    changes.replaceChildren();
    results.hidden = false;
  }

  file.addEventListener("change", () => {
    cleanedCsv = "";
    results.hidden = true;
  });

  formatButton.addEventListener("click", async () => {
    if (!file.files.length) {
      showError("Choose a CSV file before formatting.");
      return;
    }

    if (file.files[0].size > 1_000_000) {
      showError("The file exceeds the 1 MB size limit.");
      return;
    }

    formatButton.disabled = true;
    formatButton.textContent = "Formatting...";
    summary.classList.remove("csv-formatter-message");

    try {
      const response = await fetch("/admin/format", {
        method: "POST",
        body: new FormData(form)
      });
      let result;
      try {
        result = await response.json();
      } catch {
        throw new Error(response.status === 413
          ? "The file exceeds the 1 MB size limit."
          : "The server returned an unreadable formatting response.");
      }
      if (!response.ok) {
        throw new Error(result.error || "The CSV could not be formatted.");
      }
      if (typeof result.cleaned_csv !== "string"
          || !Array.isArray(result.changes)
          || !Number.isInteger(result.rows_in)
          || !Number.isInteger(result.rows_out)) {
        throw new Error("The server returned unexpected formatting results.");
      }

      cleanedCsv = result.cleaned_csv;
      summary.textContent = `${result.rows_in} row(s) in, ${result.rows_out} row(s) out.`;
      changes.replaceChildren();
      if (result.changes.length) {
        result.changes.forEach(change => {
          const item = document.createElement("li");
          item.textContent = change;
          changes.append(item);
        });
      } else {
        const item = document.createElement("li");
        item.textContent = "No changes were needed.";
        changes.append(item);
      }
      results.hidden = false;
    } catch (error) {
      showError(error instanceof Error
        ? `CSV formatting failed: ${error.message}`
        : "CSV formatting failed. Please try again.");
    } finally {
      formatButton.disabled = false;
      formatButton.textContent = "Format CSV";
    }
  });

  downloadButton.addEventListener("click", () => {
    if (!cleanedCsv) return;
    const url = URL.createObjectURL(new Blob([cleanedCsv], { type: "text/csv;charset=utf-8" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = "attendees-formatted.csv";
    link.click();
    URL.revokeObjectURL(url);
  });

  useButton.addEventListener("click", () => {
    if (!cleanedCsv) return;
    const formattedFile = new File([cleanedCsv], "attendees-formatted.csv", {
      type: "text/csv"
    });
    const transfer = new DataTransfer();
    transfer.items.add(formattedFile);
    file.files = transfer.files;
    file.dispatchEvent(new Event("change", { bubbles: true }));
  });
})();
