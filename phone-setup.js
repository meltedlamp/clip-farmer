/* Phone setup, PWA install, and Save/Share helpers. */
(function () {
  var Phone = window.CFPhone;
  if (!Phone) return;

  var deferredPrompt = null;

  function env() {
    return Phone.readEnv(window);
  }

  function registerWorker() {
    if (!("serviceWorker" in navigator)) return;
    var path = location.pathname || "/";
    if (path.indexOf("/admin") === 0) return;
    navigator.serviceWorker.register("/sw.js", { scope: "/" }).catch(function () {});
  }

  window.addEventListener("beforeinstallprompt", function (event) {
    event.preventDefault();
    deferredPrompt = event;
    document.querySelectorAll("[data-phone-install]").forEach(function (button) {
      var kind = Phone.installKind(env());
      button.hidden = kind === "ios" || kind === "installed";
    });
  });

  window.addEventListener("appinstalled", function () {
    deferredPrompt = null;
    document.querySelectorAll("[data-phone-install]").forEach(function (button) {
      button.hidden = true;
    });
  });

  async function promptInstall() {
    if (!deferredPrompt) return false;
    deferredPrompt.prompt();
    try { await deferredPrompt.userChoice; } catch (error) { /* ignore */ }
    deferredPrompt = null;
    document.querySelectorAll("[data-phone-install]").forEach(function (button) {
      button.hidden = true;
    });
    return true;
  }

  function fillGuide(root) {
    if (!root) return;
    var kind = Phone.installKind(env());
    var steps = Phone.installSteps(kind);
    var tips = Phone.phoneTips();
    var stepsHost = root.querySelector("[data-phone-steps]");
    var tipsHost = root.querySelector("[data-phone-tips]");
    var title = root.querySelector("[data-phone-kind]");
    if (title) {
      title.textContent = kind === "ios" ? "iPhone / Safari" : kind === "android" ? "Android / Chrome" : kind === "installed" ? "Installed" : "Phone setup";
    }
    if (stepsHost) {
      stepsHost.replaceChildren();
      steps.forEach(function (step) {
        var li = document.createElement("li");
        li.textContent = step;
        stepsHost.appendChild(li);
      });
    }
    if (tipsHost) {
      tipsHost.replaceChildren();
      tips.forEach(function (tip) {
        var li = document.createElement("li");
        li.textContent = tip;
        tipsHost.appendChild(li);
      });
    }
    root.querySelectorAll("[data-phone-install]").forEach(function (button) {
      var kind = Phone.installKind(env());
      button.hidden = !deferredPrompt || kind === "ios" || kind === "installed";
      button.onclick = function () { promptInstall(); };
    });
  }

  function bindGuides() {
    document.querySelectorAll("[data-phone-setup]").forEach(fillGuide);
  }

  async function saveClip(blob, fileName, title) {
    var type = (blob && blob.type) || "video/mp4";
    var file = new File([blob], fileName || "clipfarmer.mp4", { type: type });
    if (Phone.canShareFiles(navigator, file)) {
      try {
        await navigator.share({ files: [file], title: title || "Clip Farmer clip", text: title || "Clip Farmer clip" });
        return "shared";
      } catch (error) {
        if (error && error.name === "AbortError") return "cancelled";
      }
    }
    var url = URL.createObjectURL(blob);
    var link = document.createElement("a");
    link.href = url;
    link.download = fileName || "clipfarmer.mp4";
    link.rel = "noopener";
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.setTimeout(function () { URL.revokeObjectURL(url); }, 2000);
    return "downloaded";
  }

  function bindViewport() {
    var root = document.documentElement;
    function apply() {
      var vv = window.visualViewport;
      var height = vv ? vv.height : window.innerHeight;
      root.style.setProperty("--app-height", Math.round(height) + "px");
      var keyboard = 0;
      if (vv) keyboard = Math.max(0, window.innerHeight - vv.height - vv.offsetTop);
      root.style.setProperty("--kb", Math.round(keyboard) + "px");
      root.classList.toggle("kb-open", keyboard > 80);
    }
    apply();
    window.addEventListener("resize", apply);
    if (window.visualViewport) {
      window.visualViewport.addEventListener("resize", apply);
      window.visualViewport.addEventListener("scroll", apply);
    }
  }

  window.CFPhoneUI = {
    promptInstall: promptInstall,
    fillGuide: fillGuide,
    saveClip: saveClip,
    hasInstallPrompt: function () { return !!deferredPrompt; }
  };

  registerWorker();
  bindViewport();
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", bindGuides);
  else bindGuides();
})();
