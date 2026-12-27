// Runs before the page is drawn, so a chosen theme does not flash. No choice: follow the computer.
try {
  const theme = localStorage.getItem("theme");
  if (theme === "light" || theme === "dark") document.documentElement.dataset.theme = theme;
} catch {
  /* storage blocked: follow the computer */
}
