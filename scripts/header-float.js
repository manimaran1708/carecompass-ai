/* CareCompass AI — floating header
   Adds .is-scrolled to the home header once the page has moved ~48px and
   removes it back at the top. All visual change is CSS (styles/header-float.css).
   .is-settling suppresses the transition until the page has loaded, so a
   refresh while scrolled (or restored scroll) shows the card without a morph. */
(() => {
  const header = document.querySelector(".home-top__header");
  if (!header) return;

  const THRESHOLD = 48; // px scrolled before the floating state
  let queued = false;

  const update = () => {
    queued = false;
    header.classList.toggle("is-scrolled", window.scrollY > THRESHOLD);
  };
  const settle = () =>
    requestAnimationFrame(() => requestAnimationFrame(() => header.classList.remove("is-settling")));

  header.classList.add("is-settling");
  update();

  window.addEventListener(
    "scroll",
    () => {
      if (queued) return;
      queued = true;
      requestAnimationFrame(update);
    },
    { passive: true }
  );

  if (document.readyState === "complete") settle();
  else window.addEventListener("load", () => { update(); settle(); }, { once: true });
  // Back/forward cache: scroll position may differ from when the page was left
  window.addEventListener("pageshow", update);
})();
