let pageScrollY = 0;

function lockPageScroll() {
  if (document.body.classList.contains("modal-open")) return;
  pageScrollY = window.scrollY;
  document.body.style.setProperty("--modal-scroll-top", `-${pageScrollY}px`);
  document.body.classList.add("modal-open");
}

function unlockPageScroll() {
  if (document.querySelector("dialog[open]")) return;
  document.body.classList.remove("modal-open");
  document.body.style.removeProperty("--modal-scroll-top");
  window.scrollTo(0, pageScrollY);
}

document.addEventListener("click", event => {
  const target = event.target;
  if (!(target instanceof Element)) return;

  const trigger = target.closest("[data-modal-open]");
  if (trigger) {
    const dialog = document.getElementById(trigger.dataset.modalOpen);
    if (dialog instanceof HTMLDialogElement) {
      lockPageScroll();
      dialog.showModal();
      const frame = dialog.querySelector("iframe[data-lazy-src]");
      if (frame instanceof HTMLIFrameElement) {
        frame.src = frame.dataset.lazySrc;
        delete frame.dataset.lazySrc;
      }
    }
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

document.addEventListener(
  "close",
  event => {
    if (event.target instanceof HTMLDialogElement) unlockPageScroll();
  },
  true,
);
