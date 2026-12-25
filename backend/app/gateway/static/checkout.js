(function () {
  var root = document.querySelector("[data-checkout-root]");
  if (!root) return;

  var statusUrl = root.getAttribute("data-status-url") || "";
  var paymentStatus = root.getAttribute("data-payment-status") || "";
  var expiresIn = parseInt(root.getAttribute("data-expires-in") || "0", 10);
  var activeStatuses = ["pending", "requires_action", "processing", "closing"];
  var stopped = false;
  var pollTimer = null;
  var countdownTimer = null;
  var remaining = Number.isFinite(expiresIn) ? Math.max(0, expiresIn) : 0;

  var hourEl = document.getElementById("hour_show");
  var minuteEl = document.getElementById("minute_show");
  var secondEl = document.getElementById("second_show");
  var expiredEl = document.getElementById("checkout-expired");
  var orderBody = document.getElementById("checkout-order-body");

  function pad(value) {
    return (value < 10 ? "0" : "") + value;
  }

  function renderCountdown() {
    if (!hourEl || !minuteEl || !secondEl) return;
    var hours = Math.floor(remaining / 3600);
    var minutes = Math.floor((remaining % 3600) / 60);
    var seconds = remaining % 60;
    hourEl.textContent = pad(hours);
    minuteEl.textContent = pad(minutes);
    secondEl.textContent = pad(seconds);
  }

  function markExpired() {
    if (expiredEl) expiredEl.hidden = false;
    if (orderBody) orderBody.classList.add("is-expired");
    if (countdownTimer) {
      clearInterval(countdownTimer);
      countdownTimer = null;
    }
  }

  if (activeStatuses.indexOf(paymentStatus) !== -1) {
    renderCountdown();
    if (remaining <= 0) {
      markExpired();
    } else {
      countdownTimer = setInterval(function () {
        remaining = Math.max(0, remaining - 1);
        renderCountdown();
        if (remaining <= 0) markExpired();
      }, 1000);
    }
  }

  function stop() {
    stopped = true;
    if (pollTimer) {
      clearInterval(pollTimer);
      pollTimer = null;
    }
    if (countdownTimer) {
      clearInterval(countdownTimer);
      countdownTimer = null;
    }
  }

  function pollStatus() {
    if (stopped || !statusUrl) return;
    fetch(statusUrl, {
      method: "GET",
      headers: { Accept: "application/json" },
      cache: "no-store",
      credentials: "same-origin",
    })
      .then(function (response) {
        if (!response.ok) return null;
        return response.json();
      })
      .then(function (data) {
        if (!data || stopped) return;
        if (data.status === "succeeded") {
          stop();
          if (data.redirect_url) {
            window.location.assign(data.redirect_url);
          } else {
            window.location.reload();
          }
          return;
        }
        if (["failed", "canceled", "expired"].indexOf(data.status) !== -1) {
          stop();
          window.location.reload();
        }
      })
      .catch(function () {
        // 网络抖动时继续按原间隔重试，不把轮询失败当成未支付或已支付。
      });
  }

  if (statusUrl && activeStatuses.indexOf(paymentStatus) !== -1) {
    pollTimer = setInterval(pollStatus, 3000);
  }

  var detailsToggle = document.querySelector("[data-details-toggle]");
  var detailsBody = document.getElementById("order-details");
  if (detailsToggle && detailsBody) {
    detailsToggle.addEventListener("click", function () {
      var open = detailsToggle.getAttribute("aria-expanded") === "true";
      detailsToggle.setAttribute("aria-expanded", open ? "false" : "true");
      detailsBody.hidden = open;
    });
  }

  var copyButton = document.getElementById("copy-amount");
  if (copyButton) {
    copyButton.addEventListener("click", function () {
      var text = copyButton.getAttribute("data-amount") || "";
      if (!text) return;
      function fallback() {
        var input = document.getElementById("hiddenAmountInput");
        if (!input) return;
        input.value = text;
        input.select();
        try {
          document.execCommand("copy");
        } catch (err) {
          // 忽略复制失败，金额仍直接显示在页面上。
        }
      }
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(text).then(function () {
          copyButton.textContent = "金额已复制";
        }).catch(fallback);
      } else {
        fallback();
      }
    });
  }
})();
