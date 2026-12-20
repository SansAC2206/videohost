/* VideoHost — небольшие улучшения интерфейса */
(function () {
  "use strict";

  document.addEventListener("DOMContentLoaded", function () {
    // Автоматически скрывать сообщения через 6 секунд
    document.querySelectorAll(".vh-messages .alert").forEach(function (alertEl) {
      setTimeout(function () {
        if (window.bootstrap && window.bootstrap.Alert) {
          var instance = window.bootstrap.Alert.getOrCreateInstance(alertEl);
          instance.close();
        }
      }, 6000);
    });

    // Подсветка активного пункта меню по текущему адресу
    var currentPath = window.location.pathname;
    document.querySelectorAll(".vh-navbar .nav-link").forEach(function (link) {
      var href = link.getAttribute("href");
      if (href && href !== "/" && currentPath.indexOf(href) === 0) {
        link.classList.add("active");
      }
    });
  });
})();
/* ---- лайки (AJAX), drop-zone загрузки, авто-фильтры, анимация карточек ---- */
(function () {
  "use strict";

  document.addEventListener("DOMContentLoaded", function () {
    // 1. AJAX-лайки с откатом на обычный POST
    var box = document.getElementById("like-box");
    if (box) {
      var likeCount = document.getElementById("like-count");
      var dislikeCount = document.getElementById("dislike-count");
      var forms = box.querySelectorAll("form.like-form");

      var paint = function (userLike) {
        forms.forEach(function (form) {
          var input = form.querySelector('input[name="value"]');
          if (!input) return;
          var value = Number(input.value);
          var btn = form.querySelector("button");
          if (!btn) return;
          btn.classList.toggle("is-active", userLike !== null && value === userLike);
          btn.setAttribute("aria-pressed", userLike !== null && value === userLike ? "true" : "false");
        });
      };

      forms.forEach(function (form) {
        form.addEventListener("submit", function (event) {
          event.preventDefault();
          var btn = form.querySelector("button");
          if (btn && btn.disabled) return;
          if (btn) btn.disabled = true;

          fetch(form.action, {
            method: "POST",
            body: new FormData(form),
            headers: { "X-Requested-With": "XMLHttpRequest" },
            credentials: "same-origin"
          })
            .then(function (response) {
              if (!response.ok) throw new Error(String(response.status));
              return response.json();
            })
            .then(function (data) {
              if (likeCount) likeCount.textContent = data.likes;
              if (dislikeCount) dislikeCount.textContent = data.dislikes;
              paint(data.user_like === null || data.user_like === undefined ? null : Number(data.user_like));
            })
            .catch(function () {
              form.submit();
            })
            .then(function () {
              if (btn) btn.disabled = false;
            });
        });
      });
    }

    // 2. Drop-zone загрузки видеофайла
    document.querySelectorAll("[data-drop-zone]").forEach(function (zone) {
      var input = zone.querySelector('input[type="file"]');
      if (!input) return;
      var infoEl = zone.querySelector(".drop-zone-file");
      var MAX = 500 * 1024 * 1024;

      var formatSize = function (bytes) {
        var units = ["Б", "КБ", "МБ", "ГБ"];
        var i = Math.min(Math.floor(Math.log(Math.max(bytes, 1)) / Math.log(1024)), 3);
        return (bytes / Math.pow(1024, i)).toFixed(i ? 1 : 0).replace(".", ",") + " " + units[i];
      };

      var show = function (file) {
        if (!infoEl) return;
        if (!file) {
          infoEl.hidden = true;
          infoEl.textContent = "";
          infoEl.classList.remove("is-error");
          return;
        }
        infoEl.hidden = false;
        if (file.size > MAX) {
          infoEl.classList.add("is-error");
          infoEl.textContent = "Файл «" + file.name + "» больше 500 МБ";
        } else {
          infoEl.classList.remove("is-error");
          infoEl.textContent = file.name + " · " + formatSize(file.size);
        }
      };

      zone.addEventListener("click", function (event) {
        if (event.target !== input) input.click();
      });

      zone.addEventListener("keydown", function (event) {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          input.click();
        }
      });

      ["dragenter", "dragover"].forEach(function (name) {
        zone.addEventListener(name, function (event) {
          event.preventDefault();
          zone.classList.add("dragover");
        });
      });

      ["dragleave", "dragend", "drop"].forEach(function (name) {
        zone.addEventListener(name, function () {
          zone.classList.remove("dragover");
        });
      });

      zone.addEventListener("drop", function (event) {
        event.preventDefault();
        var files = event.dataTransfer && event.dataTransfer.files;
        var file = files && files[0];
        if (!file) return;
        try {
          var dt = new DataTransfer();
          dt.items.add(file);
          input.files = dt.files;
        } catch (err) {
          /* старые браузеры — файл останется выбранным вручную */
        }
        show(file);
      });

      input.addEventListener("change", function () {
        show(input.files[0]);
      });

      show(input.files[0]);
    });

    // 3. Авто-применение фильтров и подтверждение опасных действий
    document.querySelectorAll("select[data-autosubmit]").forEach(function (select) {
      select.addEventListener("change", function () {
        if (!select.form) return;
        if (select.form.requestSubmit) select.form.requestSubmit();
        else select.form.submit();
      });
    });

    document.querySelectorAll("[data-confirm]").forEach(function (el) {
      var handler = function (event) {
        if (!window.confirm(el.getAttribute("data-confirm"))) event.preventDefault();
      };
      if (el.tagName === "FORM") el.addEventListener("submit", handler);
      else el.addEventListener("click", handler);
    });

    // 4. Плавное появление карточек
    var items = document.querySelectorAll(".vh-reveal");
    var reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (!("IntersectionObserver" in window) || reduced) {
      items.forEach(function (el) { el.classList.add("is-visible"); });
    } else {
      var io = new IntersectionObserver(function (entries) {
        entries.forEach(function (entry) {
          if (entry.isIntersecting) {
            entry.target.classList.add("is-visible");
            io.unobserve(entry.target);
          }
        });
      }, { threshold: 0.12 });
      items.forEach(function (el) { io.observe(el); });
    }
  });
})();
