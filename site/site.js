// Copy the install commands; the button says so for two seconds, then returns to its label.
document.querySelectorAll("button.copy").forEach((button) => {
  const label = button.querySelector("span");
  const original = label.textContent;
  button.addEventListener("click", async () => {
    const code = button.parentElement.querySelector("code").textContent;
    try {
      await navigator.clipboard.writeText(code);
      label.textContent = button.dataset.copied;
    } catch {
      const range = document.createRange();
      range.selectNodeContents(button.parentElement.querySelector("code"));
      const selection = window.getSelection();
      selection.removeAllRanges();
      selection.addRange(range);
    }
    setTimeout(() => { label.textContent = original; }, 2000);
  });
});
