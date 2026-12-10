document.addEventListener("click", event => {
  const target = event.target;
  if (!(target instanceof Element)) return;

  const trigger = target.closest("[data-modal-open]");
  if (trigger) {
    const dialog = document.getElementById(trigger.dataset.modalOpen);
    if (dialog instanceof HTMLDialogElement) dialog.showModal();
    return;
  }

  const closeButton = target.closest("[data-modal-close]");
  if (closeButton) {
    const dialog = closeButton.closest("dialog");
    if (dialog instanceof HTMLDialogElement) dialog.close();
    return;
  }

  if (
    target instanceof HTMLDialogElement &&
    target.classList.contains("app-modal") &&
    !target.classList.contains("certificate-preview-dialog")
  ) {
    target.close();
  }
});
