/* CareCompass AI — header notes (Screens 01 and 02)
   Small disclosure panels opened from header buttons marked [data-note-trigger]:
   the Sign in notice ("not available in this prototype") and Help.
   One open at a time. Escape closes and returns focus to the button;
   a click anywhere outside closes. Nothing here authenticates. */
(() => {
  const triggers = [...document.querySelectorAll("[data-note-trigger]")];
  if (!triggers.length) return;

  const panelOf = (t) => document.getElementById(t.getAttribute("aria-controls"));
  const isOpen = (t) => t.getAttribute("aria-expanded") === "true";
  const set = (t, open) => {
    t.setAttribute("aria-expanded", String(open));
    panelOf(t).hidden = !open;
  };

  triggers.forEach((t) =>
    t.addEventListener("click", () => {
      const open = !isOpen(t);
      triggers.forEach((other) => other !== t && set(other, false));
      set(t, open);
    })
  );

  // Capture phase so an open note is closed before page-level Escape handlers
  // (dropdowns, mobile menu, side panels) act on the same key press.
  document.addEventListener(
    "keydown",
    (event) => {
      if (event.key !== "Escape") return;
      const open = triggers.find(isOpen);
      if (!open) return;
      event.stopPropagation();
      set(open, false);
      open.focus();
    },
    true
  );

  document.addEventListener("click", (event) => {
    triggers.forEach((t) => {
      if (isOpen(t) && !t.contains(event.target) && !panelOf(t).contains(event.target)) set(t, false);
    });
  });

  // Keyboard users tabbing past the last link close the note
  triggers.forEach((t) =>
    panelOf(t).addEventListener("focusout", (event) => {
      const to = event.relatedTarget;
      if (to && to !== t && !panelOf(t).contains(to)) set(t, false);
    })
  );
})();
