(() => {
  const byId = id => document.getElementById(id);
  const form = byId("generator-form");
  const file = byId("file");
  const seminar = byId("event");
  const template = byId("tpl");
  const generate = byId("generate");
  const preview = byId("preview-sample");
  const progress = byId("bar");
  const summary = byId("sum");
  const fileInfo = byId("info");
  const livePreview = byId("live");
  const stepOne = byId("step-1-state");
  const stepTwo = byId("step-2-state");
  const stepThree = byId("step-3-state");
  const dropZone = byId("drop");
  const signatoryInputs = [
    byId("signatory-one-name"),
    byId("signatory-one-title"),
    byId("signatory-two-name"),
    byId("signatory-two-title")
  ];

  if (!(form instanceof HTMLFormElement) || !(file instanceof HTMLInputElement)
      || !(seminar instanceof HTMLSelectElement) || !(template instanceof HTMLTextAreaElement)
      || !(generate instanceof HTMLButtonElement) || !(preview instanceof HTMLButtonElement)
      || !(progress instanceof HTMLProgressElement) || !(summary instanceof HTMLElement)
      || !(fileInfo instanceof HTMLElement) || !(livePreview instanceof HTMLElement)
      || !(stepOne instanceof HTMLElement) || !(stepTwo instanceof HTMLElement)
      || !(stepThree instanceof HTMLElement) || !(dropZone instanceof HTMLElement)
      || signatoryInputs.some(input => !(input instanceof HTMLInputElement))
      || !form.dataset.checkUrl || !form.dataset.previewUrl) {
    throw new Error("Batch generator markup is incomplete.");
  }

  let csvReady = false;
  let hasInvalidRows = false;
  let validationRun = 0;

  function setStepState(element, message, state) {
    element.textContent = message;
    element.dataset.state = state;
  }

  function updateReadiness() {
    const hasSeminars = seminar.options.length > 1;
    const hasSeminar = hasSeminars && Boolean(seminar.value);

    preview.disabled = !hasSeminar;
    if (!hasSeminars) {
      setStepState(stepTwo, "No seminars available", "error");
    } else {
      setStepState(stepTwo, hasSeminar ? "Seminar selected" : "Choose a seminar", hasSeminar ? "ready" : "pending");
    }

    generate.disabled = !(csvReady && hasSeminar);
    if (!hasSeminars) {
      setStepState(stepThree, "Add a seminar before generating", "error");
    } else if (csvReady && hasSeminar) {
      setStepState(stepThree, hasInvalidRows ? "Ready with row warnings" : "Ready", hasInvalidRows ? "warning" : "ready");
    } else if (!csvReady && file.files.length) {
      setStepState(stepThree, "Check the CSV", "pending");
    } else if (!hasSeminar) {
      setStepState(stepThree, "Choose a seminar", "pending");
    } else {
      setStepState(stepThree, "Upload a CSV", "pending");
    }
  }

  async function validateFile() {
    const run = ++validationRun;
    const selectedFile = file.files[0];
    csvReady = false;
    hasInvalidRows = false;
    progress.value = 0;

    if (!selectedFile) {
      fileInfo.textContent = "No file selected";
      summary.textContent = "Upload a CSV and choose a seminar to continue.";
      setStepState(stepOne, "Waiting for CSV", "pending");
      updateReadiness();
      return;
    }

    fileInfo.textContent = `${selectedFile.name} (${(selectedFile.size / 1024).toFixed(1)} KB)`;
    if (selectedFile.size > 1_000_000) {
      fileInfo.textContent += " - Maximum file size is 1 MB.";
      summary.textContent = "Choose a smaller CSV file.";
      setStepState(stepOne, "File is too large", "error");
      updateReadiness();
      return;
    }

    setStepState(stepOne, "Checking CSV...", "pending");
    summary.textContent = "Checking the CSV for valid attendee rows...";
    updateReadiness();

    try {
      const response = await fetch(form.dataset.checkUrl, {
        method: "POST",
        body: new FormData(form)
      });
      let result;
      try {
        result = await response.json();
      } catch {
        throw new Error(response.status === 413
          ? "The file exceeds the 1 MB size limit."
          : "The server returned an unreadable validation response.");
      }
      if (!response.ok) {
        throw new Error(result.error || "The CSV could not be validated.");
      }
      if (!Number.isInteger(result.total) || !Number.isInteger(result.invalid)) {
        throw new Error("The server returned unexpected validation results.");
      }
      if (run !== validationRun) return;

      csvReady = result.total > 0;
      hasInvalidRows = result.invalid > 0;
      progress.value = 100;
      if (csvReady) {
        const validLabel = `${result.total} valid attendee${result.total === 1 ? "" : "s"}`;
        const invalidLabel = `${result.invalid} invalid row${result.invalid === 1 ? "" : "s"}`;
        summary.textContent = hasInvalidRows
          ? `${validLabel}, ${invalidLabel}. Invalid rows will be skipped.`
          : `${validLabel} ready for certificate generation.`;
        setStepState(stepOne, hasInvalidRows ? "CSV ready with warnings" : "CSV ready", hasInvalidRows ? "warning" : "ready");
      } else {
        summary.textContent = "No valid attendee rows were found. Check the CSV and try again.";
        setStepState(stepOne, "No valid attendees", "error");
      }
    } catch (error) {
      if (run !== validationRun) return;
      summary.textContent = error instanceof Error
        ? `CSV check failed: ${error.message}`
        : "CSV check failed. Please try again.";
      setStepState(stepOne, "Could not validate CSV", "error");
    }

    updateReadiness();
  }

  function updateCertificatePreview() {
    livePreview.textContent = template.value;
  }

  function loadSeminarSignatories() {
    const option = seminar.selectedOptions[0];
    const data = option ? option.dataset : {};
    signatoryInputs[0].value = data.signatoryOneName || "";
    signatoryInputs[1].value = data.signatoryOneTitle || "";
    signatoryInputs[2].value = data.signatoryTwoName || "";
    signatoryInputs[3].value = data.signatoryTwoTitle || "";
  }

  template.addEventListener("input", updateCertificatePreview);
  document.querySelectorAll(".tag").forEach(button => {
    button.addEventListener("click", () => {
      template.setRangeText(
        button.textContent,
        template.selectionStart,
        template.selectionEnd,
        "end"
      );
      updateCertificatePreview();
    });
  });

  file.addEventListener("change", validateFile);
  seminar.addEventListener("change", () => {
    loadSeminarSignatories();
    updateReadiness();
  });
  dropZone.addEventListener("dragover", event => event.preventDefault());
  dropZone.addEventListener("drop", event => {
    event.preventDefault();
    if (event.dataTransfer) {
      file.files = event.dataTransfer.files;
      validateFile();
    }
  });

  preview.addEventListener("click", () => {
    if (seminar.value) {
      const query = new URLSearchParams({
        seminar_id: seminar.value,
        template: template.value,
        signatory1_name: signatoryInputs[0].value,
        signatory1_title: signatoryInputs[1].value,
        signatory2_name: signatoryInputs[2].value,
        signatory2_title: signatoryInputs[3].value
      });
      window.open(`${form.dataset.previewUrl}?${query}`, "_blank", "noopener");
    }
  });

  form.addEventListener("submit", event => {
    if (!csvReady || !seminar.value) {
      event.preventDefault();
      return;
    }
    event.preventDefault();
    setStepState(stepThree, "Generating certificates...", "pending");
    generate.disabled = true;
    progress.value = 0;
    summary.textContent = "Uploading the CSV and generating certificates...";

    const request = new XMLHttpRequest();
    let progressTimer = null;

    request.upload.addEventListener("progress", uploadEvent => {
      if (uploadEvent.lengthComputable) {
        progress.value = Math.round(uploadEvent.loaded / uploadEvent.total * 25);
      }
    });
    request.upload.addEventListener("load", () => {
      progress.value = Math.max(progress.value, 25);
      progressTimer = window.setInterval(() => {
        progress.value = Math.min(progress.value + 1, 90);
      }, 100);
    });
    request.addEventListener("load", () => {
      if (progressTimer !== null) window.clearInterval(progressTimer);

      let result;
      try {
        result = JSON.parse(request.responseText);
      } catch {
        summary.textContent = "The server returned an unreadable response. Refresh before trying again.";
        setStepState(stepThree, "Check the result", "error");
        return;
      }
      if (request.status < 200 || request.status >= 300
          || typeof result.redirect !== "string"
          || typeof result.success !== "boolean") {
        summary.textContent = "The request could not be confirmed. Refresh before trying again.";
        setStepState(stepThree, "Check the result", "error");
        return;
      }

      progress.value = 100;
      summary.textContent = result.success
        ? "Generation complete. Loading results..."
        : "Generation finished. Loading the result message...";
      setStepState(
        stepThree,
        result.success ? "Complete" : "Review result",
        result.success ? "ready" : "error"
      );
      window.setTimeout(() => window.location.assign(result.redirect), 350);
    });
    request.addEventListener("error", () => {
      if (progressTimer !== null) window.clearInterval(progressTimer);
      summary.textContent = "The request was interrupted. Refresh before trying again to avoid duplicate certificates.";
      setStepState(stepThree, "Request status unknown", "error");
    });

    request.open(form.method.toUpperCase(), form.action);
    request.setRequestHeader("X-Requested-With", "XMLHttpRequest");
    request.setRequestHeader("Accept", "application/json");
    request.send(new FormData(form));
  });

  loadSeminarSignatories();
  updateCertificatePreview();
  updateReadiness();
})();
