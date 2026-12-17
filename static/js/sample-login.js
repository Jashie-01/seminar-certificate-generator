document.querySelectorAll("[data-sample-email]").forEach((button) => {
  button.addEventListener("click", () => {
    const email = document.getElementById("email");
    const password = document.getElementById("pw");

    email.value = button.dataset.sampleEmail;
    password.value = button.dataset.samplePassword;
    email.focus();
  });
});
