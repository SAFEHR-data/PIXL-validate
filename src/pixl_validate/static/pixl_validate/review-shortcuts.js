// Keyboard shortcut on the review page: V records "Valid: no PID found".
// It clicks the normal button, so every server-side check still applies.
// It is ignored while typing, for held-down keys, and until both images have
// loaded, so a series cannot be approved before it has been seen.
document.addEventListener("keydown", (event) => {
  if (event.key.toLowerCase() !== "v" || event.repeat) return;
  if (event.ctrlKey || event.metaKey || event.altKey) return;
  const target = event.target;
  if (target.closest("input, textarea, select, [contenteditable]")) return;
  const button = document.querySelector('#review button[value="valid"]');
  if (!button || button.disabled) return;
  const images = document.querySelectorAll("#review .image-panel img");
  if ([...images].some((image) => !image.complete || image.naturalWidth === 0))
    return;
  event.preventDefault();
  button.click();
});
