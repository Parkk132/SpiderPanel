/* کنگان مودم — storefront interactions */
(function () {
  "use strict";

  var CART_KEY = "kangan_cart";
  var FAV_KEY = "kangan_favs";
  var MAX_QTY = 10;
  var FA_DIGITS = ["۰", "۱", "۲", "۳", "۴", "۵", "۶", "۷", "۸", "۹"];

  /* ------------------------------------------------------------ formatting */
  function fa(value) {
    return String(value).replace(/\d/g, function (d) {
      return FA_DIGITS[Number(d)];
    });
  }

  function group(number) {
    var plain = String(Math.max(0, Math.round(Number(number) || 0)));
    return fa(plain.replace(/\B(?=(\d{3})+(?!\d))/g, "٬"));
  }

  function money(number) {
    return group(number) + " تومان";
  }

  function csrf() {
    var meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? meta.getAttribute("content") || "" : "";
  }

  /* ------------------------------------------------------------------ cart */
  function readCart() {
    try {
      var raw = JSON.parse(window.localStorage.getItem(CART_KEY) || "[]");
      if (!Array.isArray(raw)) return [];
      return raw
        .filter(function (item) {
          return item && item.slug;
        })
        .map(function (item) {
          return {
            slug: String(item.slug),
            name: String(item.name || ""),
            price: Number(item.price) || 0,
            image: String(item.image || ""),
            quantity: Math.min(MAX_QTY, Math.max(1, Number(item.quantity) || 1)),
          };
        });
    } catch (error) {
      return [];
    }
  }

  function writeCart(items) {
    try {
      window.localStorage.setItem(CART_KEY, JSON.stringify(items));
    } catch (error) {
      /* storage unavailable — cart simply will not persist */
    }
    sync();
  }

  function cartCount(items) {
    items = items || readCart();
    return items.reduce(function (sum, item) {
      return sum + item.quantity;
    }, 0);
  }

  function cartSubtotal(items) {
    items = items || readCart();
    return items.reduce(function (sum, item) {
      return sum + item.price * item.quantity;
    }, 0);
  }

  function addToCart(payload, silent) {
    var items = readCart();
    var existing = items.find(function (item) {
      return item.slug === payload.slug;
    });
    if (existing) {
      existing.quantity = Math.min(MAX_QTY, existing.quantity + (payload.quantity || 1));
    } else {
      items.push({
        slug: payload.slug,
        name: payload.name,
        price: Number(payload.price) || 0,
        image: payload.image || "",
        quantity: Math.min(MAX_QTY, Math.max(1, payload.quantity || 1)),
      });
    }
    writeCart(items);
    if (!silent) {
      toast("«" + payload.name + "» به سبد خرید اضافه شد.");
    }
    return items;
  }

  function sync() {
    var items = readCart();
    var count = cartCount(items);
    document.querySelectorAll("[data-cart-count]").forEach(function (badge) {
      badge.textContent = fa(count);
      badge.hidden = count === 0;
    });
    var bar = document.querySelector("[data-mobile-cart-bar]");
    if (bar) {
      var totalEl = bar.querySelector("[data-mobile-cart-total]");
      if (totalEl) totalEl.textContent = money(cartSubtotal(items));
      bar.hidden = count === 0;
      document.body.classList.toggle("has-mobile-bar", count > 0);
    }
    renderCartPage();
    renderCheckout();
  }

  /* ----------------------------------------------------------------- toast */
  function toast(message, kind) {
    var stack = document.getElementById("toastStack");
    if (!stack) return;
    var el = document.createElement("div");
    el.className = "toast" + (kind === "error" ? " toast--error" : "");
    var text = document.createElement("span");
    text.textContent = message;
    el.appendChild(text);
    stack.appendChild(el);
    window.setTimeout(function () {
      el.style.opacity = "0";
      el.style.transform = "translateY(10px)";
      el.style.transition = "opacity .25s ease, transform .25s ease";
      window.setTimeout(function () {
        el.remove();
      }, 260);
    }, 3200);
  }

  /* ------------------------------------------------------------- favourites */
  function readFavs() {
    try {
      var raw = JSON.parse(window.localStorage.getItem(FAV_KEY) || "[]");
      return Array.isArray(raw) ? raw.filter(function (s) { return typeof s === "string"; }) : [];
    } catch (error) {
      return [];
    }
  }

  function writeFavs(slugs) {
    try {
      window.localStorage.setItem(FAV_KEY, JSON.stringify(slugs));
    } catch (error) {
      /* ignore */
    }
    paintFavs();
  }

  function paintFavs() {
    var favs = readFavs();
    document.querySelectorAll("[data-fav]").forEach(function (btn) {
      var slug = btn.getAttribute("data-fav");
      var active = favs.indexOf(slug) !== -1;
      btn.classList.toggle("is-active", active);
      btn.setAttribute("aria-pressed", active ? "true" : "false");
    });
  }

  function toggleFav(slug, label) {
    var favs = readFavs();
    var index = favs.indexOf(slug);
    if (index === -1) {
      favs.push(slug);
      toast("«" + (label || "محصول") + "» به علاقه‌مندی‌ها اضافه شد.");
    } else {
      favs.splice(index, 1);
      toast("از علاقه‌مندی‌ها حذف شد.");
    }
    writeFavs(favs);
  }

  /* ------------------------------------------------------------ cart page UI */
  function rowShell(item) {
    var row = document.createElement("div");
    row.className = "cart-item";
    row.setAttribute("data-cart-row", item.slug);

    var media = document.createElement("a");
    media.className = "cart-item__media";
    media.href = "/product/" + item.slug;
    var img = document.createElement("img");
    img.src = item.image;
    img.alt = item.name;
    img.loading = "lazy";
    media.appendChild(img);

    var body = document.createElement("div");
    var name = document.createElement("a");
    name.className = "cart-item__name";
    name.href = "/product/" + item.slug;
    name.textContent = item.name;
    var meta = document.createElement("p");
    meta.className = "cart-item__meta";
    meta.textContent = "قیمت واحد: " + money(item.price);
    body.appendChild(name);
    body.appendChild(meta);

    var side = document.createElement("div");
    side.className = "cart-item__side";

    var qty = document.createElement("div");
    qty.className = "qty";
    var dec = document.createElement("button");
    dec.type = "button";
    dec.setAttribute("data-qty-dec", item.slug);
    dec.setAttribute("aria-label", "کاهش تعداد");
    dec.textContent = "−";
    var value = document.createElement("span");
    value.textContent = fa(item.quantity);
    var inc = document.createElement("button");
    inc.type = "button";
    inc.setAttribute("data-qty-inc", item.slug);
    inc.setAttribute("aria-label", "افزایش تعداد");
    inc.textContent = "+";
    qty.appendChild(dec);
    qty.appendChild(value);
    qty.appendChild(inc);

    var lineTotal = document.createElement("strong");
    lineTotal.textContent = money(item.price * item.quantity);

    var remove = document.createElement("button");
    remove.type = "button";
    remove.className = "link-danger";
    remove.setAttribute("data-cart-remove", item.slug);
    remove.textContent = "حذف";

    side.appendChild(qty);
    side.appendChild(lineTotal);
    side.appendChild(remove);

    row.appendChild(media);
    row.appendChild(body);
    row.appendChild(side);
    return row;
  }

  function renderCartPage() {
    var root = document.querySelector("[data-cart-page]");
    if (!root) return;
    var items = readCart();
    var list = root.querySelector("[data-cart-items]");
    var empty = root.querySelector("[data-cart-empty]");
    var layout = root.querySelector("[data-cart-layout]");
    var countLabel = root.querySelector("[data-cart-count-label]");
    var subtotalEl = root.querySelector("[data-cart-subtotal]");
    var totalEl = root.querySelector("[data-cart-total]");

    if (list) {
      list.innerHTML = "";
      items.forEach(function (item) {
        list.appendChild(rowShell(item));
      });
    }
    if (empty) empty.hidden = items.length > 0;
    if (layout) layout.hidden = items.length === 0;
    if (countLabel) countLabel.textContent = fa(cartCount(items));
    if (subtotalEl) subtotalEl.textContent = money(cartSubtotal(items));
    if (totalEl) totalEl.textContent = money(cartSubtotal(items));
  }

  /* ------------------------------------------------------------- checkout UI */
  function renderCheckout() {
    var form = document.querySelector("[data-checkout-form]");
    if (!form) return;
    var items = readCart();
    var shipping = Number(form.getAttribute("data-shipping") || 0) || 0;
    var hidden = form.querySelector('input[name="items"]');
    if (hidden) {
      hidden.value = JSON.stringify(
        items.map(function (item) {
          return { slug: item.slug, quantity: item.quantity };
        })
      );
    }
    var list = document.querySelector("[data-checkout-items]");
    if (list) {
      list.innerHTML = "";
      items.forEach(function (item) {
        var row = document.createElement("div");
        row.className = "summary__row";
        var label = document.createElement("span");
        label.textContent = item.name + " × " + fa(item.quantity);
        var price = document.createElement("strong");
        price.textContent = money(item.price * item.quantity);
        row.appendChild(label);
        row.appendChild(price);
        list.appendChild(row);
      });
      if (!items.length) {
        var note = document.createElement("p");
        note.className = "summary__row";
        note.textContent = "سبد خرید شما خالی است.";
        list.appendChild(note);
      }
    }
    var subtotal = cartSubtotal(items);
    var subtotalEl = document.querySelector("[data-checkout-subtotal]");
    if (subtotalEl) subtotalEl.textContent = money(subtotal);
    var shippingEl = document.querySelector("[data-checkout-shipping]");
    if (shippingEl) shippingEl.textContent = shipping > 0 ? money(shipping) : "پس از تأیید سفارش";
    var totalEl = document.querySelector("[data-checkout-total]");
    if (totalEl) totalEl.textContent = money(subtotal + shipping);
    var emptyNote = document.querySelector("[data-checkout-empty]");
    if (emptyNote) emptyNote.hidden = items.length > 0;
    var submit = form.querySelector('button[type="submit"]');
    if (submit) submit.disabled = items.length === 0;
  }

  /* --------------------------------------------------------------- gallery */
  function initGallery() {
    var gallery = document.querySelector("[data-gallery]");
    if (!gallery) return;
    var main = gallery.querySelector("[data-gallery-main]");
    var thumbs = gallery.querySelectorAll("[data-gallery-thumb]");
    if (!main || !thumbs.length) return;
    thumbs.forEach(function (thumb) {
      thumb.addEventListener("click", function () {
        var src = thumb.getAttribute("data-src");
        if (!src) return;
        main.src = src;
        thumbs.forEach(function (other) {
          other.classList.toggle("is-active", other === thumb);
        });
      });
    });
  }

  /* ------------------------------------------------------------------ forms */
  function initNewsletter() {
    document.querySelectorAll("[data-newsletter]").forEach(function (form) {
      form.addEventListener("submit", function (event) {
        event.preventDefault();
        var note = form.parentElement.querySelector("[data-newsletter-note]");
        var email = form.querySelector('input[name="email"]');
        if (!email || !email.value.trim()) {
          if (note) {
            note.className = "form-note is-error";
            note.textContent = "آدرس ایمیل خود را وارد کنید.";
          }
          return;
        }
        var data = new FormData();
        data.append("email", email.value.trim());
        data.append("csrf_token", csrf());
        fetch("/api/newsletter", { method: "POST", body: data, credentials: "same-origin" })
          .then(function (response) {
            return response.json().then(function (body) {
              return { ok: response.ok, body: body };
            });
          })
          .then(function (result) {
            if (note) {
              note.className = "form-note " + (result.ok ? "is-success" : "is-error");
              note.textContent = result.body.message || "ثبت انجام نشد.";
            }
            if (result.ok) form.reset();
          })
          .catch(function () {
            if (note) {
              note.className = "form-note is-error";
              note.textContent = "ارتباط برقرار نشد. لطفاً دوباره تلاش کنید.";
            }
          });
      });
    });
  }

  function initReviewForm() {
    document.querySelectorAll("[data-review-form]").forEach(function (form) {
      form.addEventListener("submit", function (event) {
        event.preventDefault();
        var note = form.querySelector("[data-review-note]");
        var data = new FormData(form);
        data.append("csrf_token", csrf());
        fetch("/api/reviews", { method: "POST", body: data, credentials: "same-origin" })
          .then(function (response) {
            return response.json().then(function (body) {
              return { ok: response.ok, body: body };
            });
          })
          .then(function (result) {
            if (note) {
              note.className = "form-note " + (result.ok ? "is-success" : "is-error");
              note.textContent = result.body.message || "ثبت نظر انجام نشد.";
            }
            if (result.ok) form.reset();
          })
          .catch(function () {
            if (note) {
              note.className = "form-note is-error";
              note.textContent = "ارتباط برقرار نشد. لطفاً دوباره تلاش کنید.";
            }
          });
      });
    });
  }

  /* -------------------------------------------------------------------- nav */
  function initMobileMenu() {
    var panel = document.querySelector("[data-mobile-panel]");
    if (!panel) return;
    var openBtn = document.querySelector("[data-mobile-open]");
    var closeBtn = panel.querySelector("[data-mobile-close]");

    function open() {
      panel.classList.add("is-open");
      panel.setAttribute("aria-hidden", "false");
      document.body.classList.add("no-scroll");
      if (openBtn) openBtn.setAttribute("aria-expanded", "true");
    }

    function close() {
      panel.classList.remove("is-open");
      panel.setAttribute("aria-hidden", "true");
      document.body.classList.remove("no-scroll");
      if (openBtn) openBtn.setAttribute("aria-expanded", "false");
    }

    if (openBtn) openBtn.addEventListener("click", open);
    if (closeBtn) closeBtn.addEventListener("click", close);
    panel.addEventListener("click", function (event) {
      if (event.target === panel) close();
    });
    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape" && panel.classList.contains("is-open")) close();
    });
  }

  function initFaq() {
    document.querySelectorAll(".faq-item").forEach(function (item) {
      var button = item.querySelector(".faq-q");
      if (!button) return;
      button.addEventListener("click", function () {
        var isOpen = item.classList.toggle("is-open");
        button.setAttribute("aria-expanded", isOpen ? "true" : "false");
      });
    });
  }

  function initReveal() {
    var nodes = document.querySelectorAll(".reveal");
    if (!nodes.length) return;
    if (!("IntersectionObserver" in window)) {
      nodes.forEach(function (node) {
        node.classList.add("is-visible");
      });
      return;
    }
    var observer = new IntersectionObserver(
      function (entries) {
        entries.forEach(function (entry) {
          if (entry.isIntersecting) {
            entry.target.classList.add("is-visible");
            observer.unobserve(entry.target);
          }
        });
      },
      { threshold: 0.08, rootMargin: "0px 0px -40px 0px" }
    );
    nodes.forEach(function (node) {
      observer.observe(node);
    });
  }

  /* ------------------------------------------------------------- delegation */
  document.addEventListener("click", function (event) {
    var addBtn = event.target.closest("[data-add-to-cart]");
    if (addBtn) {
      event.preventDefault();
      addToCart({
        slug: addBtn.getAttribute("data-slug"),
        name: addBtn.getAttribute("data-name"),
        price: addBtn.getAttribute("data-price"),
        image: addBtn.getAttribute("data-image"),
        quantity: Number(addBtn.getAttribute("data-quantity") || 1) || 1,
      });
      return;
    }

    var buyBtn = event.target.closest("[data-buy-now]");
    if (buyBtn) {
      event.preventDefault();
      addToCart(
        {
          slug: buyBtn.getAttribute("data-slug"),
          name: buyBtn.getAttribute("data-name"),
          price: buyBtn.getAttribute("data-price"),
          image: buyBtn.getAttribute("data-image"),
          quantity: Number(buyBtn.getAttribute("data-quantity") || 1) || 1,
        },
        true
      );
      window.location.href = "/checkout";
      return;
    }

    var favBtn = event.target.closest("[data-fav]");
    if (favBtn) {
      event.preventDefault();
      toggleFav(favBtn.getAttribute("data-fav"), favBtn.getAttribute("data-name"));
      return;
    }

    var incBtn = event.target.closest("[data-qty-inc]");
    if (incBtn) {
      event.preventDefault();
      var slugInc = incBtn.getAttribute("data-qty-inc");
      var itemsInc = readCart();
      itemsInc.forEach(function (item) {
        if (item.slug === slugInc) item.quantity = Math.min(MAX_QTY, item.quantity + 1);
      });
      writeCart(itemsInc);
      return;
    }

    var decBtn = event.target.closest("[data-qty-dec]");
    if (decBtn) {
      event.preventDefault();
      var slugDec = decBtn.getAttribute("data-qty-dec");
      var itemsDec = readCart();
      itemsDec.forEach(function (item) {
        if (item.slug === slugDec) item.quantity = Math.max(1, item.quantity - 1);
      });
      writeCart(itemsDec);
      return;
    }

    var removeBtn = event.target.closest("[data-cart-remove]");
    if (removeBtn) {
      event.preventDefault();
      var slugRemove = removeBtn.getAttribute("data-cart-remove");
      writeCart(
        readCart().filter(function (item) {
          return item.slug !== slugRemove;
        })
      );
      toast("محصول از سبد خرید حذف شد.");
      return;
    }

    var clearBtn = event.target.closest("[data-cart-clear]");
    if (clearBtn) {
      event.preventDefault();
      writeCart([]);
      toast("سبد خرید خالی شد.");
    }
  });

  /* ------------------------------------------------------------------- boot */
  function boot() {
    paintFavs();
    sync();
    initMobileMenu();
    initFaq();
    initReveal();
    initGallery();
    initNewsletter();
    initReviewForm();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();
