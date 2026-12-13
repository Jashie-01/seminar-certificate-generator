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

const verificationForm = document.querySelector(".verification-form");

function replaceVerificationResult(result) {
  const currentResult = document.querySelector("[data-verification-result]");
  if (currentResult) {
    currentResult.replaceWith(result);
  } else {
    verificationForm.insertAdjacentElement("afterend", result);
  }
}

function makeVerificationResult(message, valid) {
  const result = document.createElement("p");
  result.className = `box verification-result verification-result--${valid ? "success" : "invalid"}`;
  result.setAttribute("role", valid ? "status" : "alert");
  result.dataset.verificationResult = "";
  const icon = document.createElement("span");
  icon.className = "verification-result-icon";
  icon.setAttribute("aria-hidden", "true");
  icon.textContent = valid ? "✓" : "×";
  const hidden = document.createElement("span");
  hidden.className = "visually-hidden";
  hidden.textContent = valid ? "Certificate verified." : "Certificate not verified.";
  const text = document.createElement("span");
  text.textContent = message;
  result.append(icon, hidden, text);
  return result;
}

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
      const response = await fetch(
        `/api/certificates/${encodeURIComponent(code.toUpperCase())}`,
        { headers: { Accept: "application/json" } }
      );
      if (!response.ok) {
        if (response.status === 404) {
          replaceVerificationResult(
            makeVerificationResult(
              `No certificate has the code ${code.toUpperCase()}. Check the spelling.`,
              false
            )
          );
        } else {
          throw new Error(`Verification request failed with status ${response.status}`);
        }
      } else {
        const certificate = await response.json();
        replaceVerificationResult(
          makeVerificationResult(
            `${certificate.name} attended ${certificate.title} on ${certificate.date}.`,
            true
          )
        );
      }

      history.replaceState(null, "", `${url.pathname}?${url.searchParams}`);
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
