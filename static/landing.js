const menuToggle = document.getElementById("landing-menu-toggle");
const landingNav = document.getElementById("landing-nav");

if (menuToggle && landingNav) {
  menuToggle.addEventListener("click", () => {
    const expanded = menuToggle.getAttribute("aria-expanded") === "true";
    menuToggle.setAttribute("aria-expanded", String(!expanded));
    landingNav.classList.toggle("is-open", !expanded);
  });

  landingNav.querySelectorAll("a").forEach((link) => {
    link.addEventListener("click", () => {
      menuToggle.setAttribute("aria-expanded", "false");
      landingNav.classList.remove("is-open");
    });
  });
}

const verificationForm = document.querySelector("form.verification-form");

if (verificationForm) {
  verificationForm.addEventListener("submit", async (event) => {
    event.preventDefault();

    const scrollX = window.scrollX;
    const scrollY = window.scrollY;
    const code = verificationForm.elements.namedItem("code").value.trim();
    const url = new URL(verificationForm.action, window.location.href);
    url.hash = "";
    url.search = new URLSearchParams({ code }).toString();

    const submitButton = verificationForm.querySelector('button[type="submit"]');
    submitButton.disabled = true;

    try {
      const response = await fetch(url);
      if (!response.ok) {
        throw new Error(`Verification request failed with status ${response.status}`);
      }

      const responseHtml = await response.text();
      const responseDocument = new DOMParser().parseFromString(responseHtml, "text/html");
      const nextResult = responseDocument.querySelector("[data-verification-result]");
      if (!nextResult) {
        throw new Error("Verification response did not contain a result");
      }

      const currentResult = document.querySelector("[data-verification-result]");
      const result = document.importNode(nextResult, true);
      if (currentResult) {
        currentResult.replaceWith(result);
      } else {
        verificationForm.insertAdjacentElement("afterend", result);
      }

      const resultUrl = new URL(response.url);
      history.replaceState(
        null,
        "",
        `${resultUrl.pathname}${resultUrl.search}#${verificationForm.dataset.anchor}`
      );
      verificationForm.elements.namedItem("code").value = code.toUpperCase();
    } catch (error) {
      console.error("Certificate verification failed:", error);
      const errorResult = document.createElement("p");
      errorResult.className = "box verification-result verification-result--invalid";
      errorResult.setAttribute("role", "alert");
      errorResult.dataset.verificationResult = "";
      const errorIcon = document.createElement("span");
      errorIcon.className = "verification-result-icon";
      errorIcon.setAttribute("aria-hidden", "true");
      errorIcon.textContent = "×";
      errorResult.append(
        errorIcon,
        document.createTextNode("Unable to verify this certificate right now. Please try again.")
      );

      const currentResult = document.querySelector("[data-verification-result]");
      if (currentResult) {
        currentResult.replaceWith(errorResult);
      } else {
        verificationForm.insertAdjacentElement("afterend", errorResult);
      }
    } finally {
      submitButton.disabled = false;
      window.scrollTo({ left: scrollX, top: scrollY, behavior: "instant" });
    }
  });
}
