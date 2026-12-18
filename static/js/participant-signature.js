(() => {
  const canvas = document.getElementById("participant-signature-pad");
  const clearButton = document.getElementById("clear-participant-signature");
  const form = document.getElementById("participant-signature-form");
  const dataInput = document.getElementById("participant-signature-data");
  if (!(canvas instanceof HTMLCanvasElement)
      || !(clearButton instanceof HTMLButtonElement)
      || !(form instanceof HTMLFormElement)
      || !(dataInput instanceof HTMLInputElement)) return;

  const context = canvas.getContext("2d");
  context.fillStyle = "#ffffff";
  context.fillRect(0, 0, canvas.width, canvas.height);
  context.strokeStyle = "#111827";
  context.lineWidth = 3;
  context.lineCap = "round";
  context.lineJoin = "round";

  let drawing = false;
  let lastPoint = null;

  function pointFromEvent(event) {
    const rect = canvas.getBoundingClientRect();
    return {
      x: (event.clientX - rect.left) * (canvas.width / rect.width),
      y: (event.clientY - rect.top) * (canvas.height / rect.height),
    };
  }

  function begin(event) {
    drawing = true;
    lastPoint = pointFromEvent(event);
  }

  function move(event) {
    if (!drawing || !lastPoint) return;
    const point = pointFromEvent(event);
    context.beginPath();
    context.moveTo(lastPoint.x, lastPoint.y);
    context.lineTo(point.x, point.y);
    context.stroke();
    lastPoint = point;
  }

  function end() {
    drawing = false;
    lastPoint = null;
  }

  canvas.addEventListener("pointerdown", event => {
    canvas.setPointerCapture(event.pointerId);
    begin(event);
  });
  canvas.addEventListener("pointermove", move);
  canvas.addEventListener("pointerup", end);
  canvas.addEventListener("pointercancel", end);

  clearButton.addEventListener("click", () => {
    context.clearRect(0, 0, canvas.width, canvas.height);
    context.fillStyle = "#ffffff";
    context.fillRect(0, 0, canvas.width, canvas.height);
  });

  form.addEventListener("submit", event => {
    dataInput.value = canvas.toDataURL("image/png");
  });
})();
