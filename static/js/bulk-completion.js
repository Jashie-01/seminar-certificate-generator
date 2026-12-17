document.addEventListener("DOMContentLoaded", () => {
  const selectAll = document.getElementById("select-all-applications");
  const participants = Array.from(
    document.querySelectorAll(".application-select")
  );

  if (!selectAll) return;

  selectAll.addEventListener("change", () => {
    participants.forEach((checkbox) => {
      checkbox.checked = selectAll.checked;
    });
  });

  participants.forEach((checkbox) => {
    checkbox.addEventListener("change", () => {
      selectAll.checked =
        participants.length > 0 &&
        participants.every((participant) => participant.checked);
    });
  });
});
