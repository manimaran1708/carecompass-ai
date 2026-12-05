/* CareCompass AI — Screen 01 interactions
   Disclosure-pattern nav (not ARIA menus): buttons toggle lists of links,
   Tab moves through links normally, arrow keys are a convenience.
   Escape closes the open dropdown (or the mobile menu) and restores focus. */
(() => {
  const header = document.querySelector(".site-header");
  const nav = document.getElementById("site-nav");
  const menuToggle = document.querySelector(".menu-toggle");
  const disclosures = [...document.querySelectorAll(".site-nav__link[aria-controls]")];
  const panelFor = (button) => document.getElementById(button.getAttribute("aria-controls"));
  const linksIn = (button) => [...panelFor(button).querySelectorAll("a")];
  const isOpen = (el) => el.getAttribute("aria-expanded") === "true";

  /* ---------- Nav disclosures (Find care, Benefits) ---------- */
  const setDisclosure = (button, open) => {
    button.setAttribute("aria-expanded", String(open));
    panelFor(button).hidden = !open;
  };
  const closeAllDisclosures = (except) =>
    disclosures.forEach((b) => b !== except && setDisclosure(b, false));

  disclosures.forEach((button) => {
    const item = button.parentElement;

    button.addEventListener("click", () => {
      const open = !isOpen(button);
      closeAllDisclosures(button);
      setDisclosure(button, open);
    });

    // ArrowDown/ArrowUp on the button opens and moves into the list
    button.addEventListener("keydown", (event) => {
      if (event.key !== "ArrowDown" && event.key !== "ArrowUp") return;
      event.preventDefault();
      closeAllDisclosures(button);
      setDisclosure(button, true);
      const links = linksIn(button);
      (event.key === "ArrowDown" ? links[0] : links[links.length - 1]).focus();
    });

    // Arrow keys / Home / End move between links inside an open list
    panelFor(button).addEventListener("keydown", (event) => {
      const links = linksIn(button);
      const i = links.indexOf(document.activeElement);
      const target = {
        ArrowDown: links[(i + 1) % links.length],
        ArrowUp: links[(i - 1 + links.length) % links.length],
        Home: links[0],
        End: links[links.length - 1],
      }[event.key];
      if (target) {
        event.preventDefault();
        target.focus();
      }
    });

    // Close when keyboard focus leaves the item (button + its list)
    item.addEventListener("focusout", (event) => {
      if (event.relatedTarget && !item.contains(event.relatedTarget)) setDisclosure(button, false);
    });
  });

  /* ---------- Mobile menu ---------- */
  const setMenu = (open) => {
    menuToggle.setAttribute("aria-expanded", String(open));
    nav.dataset.open = String(open);
    if (!open) closeAllDisclosures();
  };
  menuToggle.addEventListener("click", () => setMenu(!isOpen(menuToggle)));

  /* ---------- Sign in (not available in the prototype) ---------- */
  // A disclosure, not a link: it explains that sign-in isn't part of the
  // prototype instead of pretending to authenticate.
  const signIn = document.getElementById("sign-in");
  const signInNote = signIn && document.getElementById(signIn.getAttribute("aria-controls"));
  const setSignIn = (open) => {
    if (!signIn) return;
    signIn.setAttribute("aria-expanded", String(open));
    signInNote.hidden = !open;
  };
  if (signIn) {
    signIn.addEventListener("click", () => {
      const open = !isOpen(signIn);
      closeAllDisclosures();
      setSignIn(open);
    });
  }
  // Opening a nav dropdown closes the Sign in note
  disclosures.forEach((b) => b.addEventListener("click", () => setSignIn(false)));

  /* ---------- Dismiss: Escape and outside click ---------- */
  document.addEventListener("keydown", (event) => {
    if (event.key !== "Escape") return;
    const openButton = disclosures.find(isOpen);
    if (signIn && isOpen(signIn)) {
      setSignIn(false);
      signIn.focus();
    } else if (openButton) {
      setDisclosure(openButton, false);
      openButton.focus();
    } else if (isOpen(menuToggle)) {
      setMenu(false);
      menuToggle.focus();
    }
  });
  document.addEventListener("click", (event) => {
    if (signIn && !signIn.contains(event.target) && !signInNote.contains(event.target)) setSignIn(false);
    if (header.contains(event.target)) return;
    closeAllDisclosures();
    setMenu(false);
  });

  /* ---------- Search ---------- */
  // Navigates to the results screen with the query (?q=). Empty submits stay
  // on the page and return focus to the field.
  const form = document.getElementById("care-search");
  const input = document.getElementById("care-search-input");
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    const query = input.value.trim();
    if (!query) {
      input.value = "";
      input.focus();
      return;
    }
    window.location.href = `results.html?q=${encodeURIComponent(query)}`;
  });

  /* ---------- Footer: Start a search ---------- */
  // Returns the member to the hero composer and moves focus into it.
  const startSearch = document.getElementById("start-search");
  if (startSearch) {
    startSearch.addEventListener("click", () => {
      const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
      form.scrollIntoView({ behavior: reduce ? "auto" : "smooth", block: "center" });
      input.focus({ preventScroll: true });
    });
  }

  /* ---------- Disabled action cards ---------- */
  // Links can't take the disabled attribute; aria-disabled cards stay
  // focusable (so their state is announced) but do nothing when activated.
  document.addEventListener("click", (event) => {
    const card = event.target.closest('.action-card[aria-disabled="true"]');
    if (card) event.preventDefault();
  });
})();
