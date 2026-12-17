/* کنگان مودم — storefront interactions */
(function () {
  "use strict";

  document.documentElement.classList.add("js");

  const $ = (sel, root) => (root || document).querySelector(sel);
  const $$ = (sel, root) => Array.from((root || document).querySelectorAll(sel));

  /* ------------------------------------------------------------ toasts */
  function toast(message, type) {
    if (!message) return;
    let stack = $("#toastStack");
    if (!stack) {
      stack = document.createElement("div");
      stack.id = "toastStack";
      stack.className = "toast-stack";
      stack.setAttribute("aria-live", "polite");
      document.body.appendChild(stack);
    }
    const el = document.createElement("div");
    el.className = "toast toast--" + (type || "ok");
    el.setAttribute("role", type === "err" ? "alert" : "status");
    el.textContent = message;
    stack.appendChild(el);
    setTimeout(() => {
      el.classList.add("is-hiding");
      setTimeout(() => el.remove(), 300);
    }, 4200);
  }

  $$(".toast-stack .toast").forEach((el) => {
    setTimeout(() => {
      el.classList.add("is-hiding");
      setTimeout(() => el.remove(), 300);
    }, 5200);
  });

  /* ------------------------------------------------------------ header */
  const header = $("#siteHeader");
  if (header) {
    const onScroll = () => header.classList.toggle("is-scrolled", window.scrollY > 8);
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
  }

  const menu = $("#mobileMenu");
  const menuToggle = $("[data-menu-toggle]");
  const closeMenu = () => {
    if (!menu || menu.hidden) return;
    menu.hidden = true;
    document.body.style.overflow = "";
    if (menuToggle) menuToggle.setAttribute("aria-expanded", "false");
  };
  if (menuToggle && menu) {
    menuToggle.addEventListener("click", () => {
      const open = menu.hidden;
      menu.hidden = !open;
      document.body.style.overflow = open ? "hidden" : "";
      menuToggle.setAttribute("aria-expanded", String(open));
    });
    menu.addEventListener("click", (event) => {
      if (event.target === menu) closeMenu();
    });
  }

  const searchToggle = $("[data-search-toggle]");
  const searchBar = $("[data-search-bar]");
  if (searchToggle && searchBar) {
    searchToggle.addEventListener("click", () => {
      const open = searchBar.hidden;
      searchBar.hidden = !open;
      searchToggle.setAttribute("aria-expanded", String(open));
      if (open) {
        const input = searchBar.querySelector("input");
        if (input) input.focus();
      }
    });
  }

  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      closeMenu();
      if (searchBar && !searchBar.hidden) {
        searchBar.hidden = true;
        if (searchToggle) searchToggle.setAttribute("aria-expanded", "false");
      }
    }
  });

  /* ------------------------------------------------------------ reveal */
  const revealables = $$("[data-reveal]");
  if (revealables.length && "IntersectionObserver" in window) {
    const observer = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (!entry.isIntersecting) return;
          entry.target.classList.add("is-revealed");
          observer.unobserve(entry.target);
        });
      },
      { rootMargin: "0px 0px -8% 0px", threshold: 0.05 }
    );
    revealables.forEach((el, index) => {
      el.style.transitionDelay = Math.min(index % 4, 3) * 60 + "ms";
      observer.observe(el);
    });
  } else {
    revealables.forEach((el) => el.classList.add("is-revealed"));
  }

  /* ------------------------------------------------------------ quantity */
  document.addEventListener("click", (event) => {
    const step = event.target.closest("[data-qty-step]");
    if (!step) return;
    const wrap = step.closest("[data-qty]");
    const input = wrap && wrap.querySelector("input");
    if (!input) return;
    const min = Number(input.min || 1);
    const max = Number(input.max || 10);
    const next = Math.min(max, Math.max(min, (Number(input.value) || min) + Number(step.dataset.qtyStep)));
    input.value = next;
    input.dispatchEvent(new Event("change", { bubbles: true }));
  });

  /* ------------------------------------------------------------ gallery */
  const galleryMain = $("[data-gallery-main]");
  if (galleryMain) {
    $$("[data-gallery-src]").forEach((thumb) => {
      thumb.addEventListener("click", () => {
        galleryMain.src = thumb.dataset.gallerySrc;
        $$("[data-gallery-src]").forEach((other) => {
          other.classList.toggle("is-active", other === thumb);
          other.setAttribute("aria-selected", other === thumb ? "true" : "false");
        });
      });
    });
  }

  /* ------------------------------------------------------------ ajax forms */
  function setCount(selector, value) {
    $$(selector).forEach((badge) => {
      badge.textContent = String(value).replace(/\d/g, (d) => "۰۱۲۳۴۵۶۷۸۹"[Number(d)]);
      badge.hidden = Number(value) === 0;
    });
  }

  document.addEventListener("submit", async (event) => {
    const form = event.target.closest("form[data-ajax]");
    if (!form) return;
    event.preventDefault();
    const button = form.querySelector("button[type=submit]");
    if (button) button.disabled = true;
    try {
      const response = await fetch(form.action, {
        method: form.method || "POST",
        body: new FormData(form),
        headers: { "X-Requested-With": "fetch", Accept: "application/json" },
        credentials: "same-origin",
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok || data.ok === false) {
        toast(data.message || "انجام این عملیات ممکن نبود. دوباره تلاش کنید.", "err");
        return;
      }
      if (typeof data.cart_count === "number") setCount("[data-cart-count]", data.cart_count);
      if (typeof data.fav_count === "number") setCount("[data-fav-count]", data.fav_count);

      const favButton = form.querySelector(".fav-btn, button");
      if (form.dataset.toast === "fav" && typeof data.active === "boolean") {
        if (favButton) {
          favButton.classList.toggle("is-on", data.active);
          favButton.setAttribute("aria-pressed", data.active ? "true" : "false");
        }
        toast(data.active ? "به علاقه‌مندی‌ها اضافه شد." : "از علاقه‌مندی‌ها حذف شد.");
      } else if (form.dataset.toast === "newsletter") {
        const note = form.querySelector("[data-form-note]");
        if (note) {
          note.textContent = data.message || "ایمیل شما ثبت شد.";
          note.classList.toggle("is-error", !data.ok);
        }
        if (data.ok) form.reset();
      } else if (data.message) {
        toast(data.message);
      } else {
        toast("انجام شد.");
      }

      if (/\/(cart\/(update|remove)|compare\/toggle)/.test(form.action)) {
        setTimeout(() => window.location.reload(), 350);
      }
    } catch (error) {
      toast("ارتباط با فروشگاه برقرار نشد. اتصال اینترنت را بررسی کنید.", "err");
    } finally {
      if (button) button.disabled = false;
    }
  });
})();
