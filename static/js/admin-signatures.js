const signatureCanvas = document.getElementById("signatory-signature-canvas");
const signatureForm = document.getElementById("signatory-signature-form");

if (signatureCanvas && signatureForm) {
  const context = signatureCanvas.getContext("2d");
  const signatureData = document.getElementById("signature-data");
  const signatureStatus = document.getElementById("signature-status");
  const signatoryName = document.getElementById("signatory-name");
  const clearButton = document.getElementById("clear-signature");
  let drawing = false;
  let hasSignature = false;

  context.lineCap = "round";
  context.lineJoin = "round";
  context.lineWidth = 8;
  context.strokeStyle = "#0f172a";

  const pointFor = (event) => {
    const bounds = signatureCanvas.getBoundingClientRect();
    return {
      x: (event.clientX - bounds.left) * (signatureCanvas.width / bounds.width),
      y: (event.clientY - bounds.top) * (signatureCanvas.height / bounds.height),
    };
  };

  signatureCanvas.addEventListener("pointerdown", (event) => {
    event.preventDefault();
    signatureCanvas.setPointerCapture(event.pointerId);
    const point = pointFor(event);
    drawing = true;
    hasSignature = true;
    context.beginPath();
    context.moveTo(point.x, point.y);
    context.lineTo(point.x + 0.1, point.y + 0.1);
    context.stroke();
    context.beginPath();
    context.moveTo(point.x, point.y);
  });

  signatureCanvas.addEventListener("pointermove", (event) => {
    if (!drawing) return;
    event.preventDefault();
    const point = pointFor(event);
    context.lineTo(point.x, point.y);
    context.stroke();
  });

  const stopDrawing = () => {
    drawing = false;
    context.beginPath();
  };

  signatureCanvas.addEventListener("pointerup", stopDrawing);
  signatureCanvas.addEventListener("pointercancel", stopDrawing);

  clearButton.addEventListener("click", () => {
    context.clearRect(0, 0, signatureCanvas.width, signatureCanvas.height);
    hasSignature = false;
    signatureData.value = "";
    signatureStatus.textContent = "Canvas cleared. Draw before saving.";
    signatureCanvas.focus();
  });

  document.querySelectorAll(".use-saved-signatory").forEach((button) => {
    button.addEventListener("click", () => {
      signatoryName.value = button.dataset.signatoryName;
      signatoryName.focus();
      signatureStatus.textContent = "Draw a replacement signature for this name.";
    });
  });

  signatureForm.addEventListener("submit", (event) => {
    if (!hasSignature) {
      event.preventDefault();
      signatureStatus.textContent = "Please draw a signature before saving.";
      signatureCanvas.focus();
      return;
    }

    signatureData.value = signatureCanvas.toDataURL("image/png");
  });
}
