/* Phone Mode helpers for Clip Farmer. Classic script for the browser, plus Node tests via vm. */
(function (root) {
  "use strict";

  function str(value) {
    return String(value || "");
  }

  function isIOS(ua, platform, maxTouchPoints) {
    ua = str(ua);
    if (/iPhone|iPad|iPod/i.test(ua)) return true;
    if (platform === "MacIntel" && (Number(maxTouchPoints) || 0) > 1) return true;
    return false;
  }

  function isAndroid(ua) {
    return /Android/i.test(str(ua));
  }

  function isPhoneLike(info) {
    info = info || {};
    var ua = str(info.ua);
    var width = Number(info.width) || 0;
    var coarse = !!info.coarse;
    var touch = Number(info.maxTouchPoints) || 0;
    if (isIOS(ua, info.platform, touch) || isAndroid(ua)) return true;
    if (/Mobile|webOS|BlackBerry|IEMobile|Opera Mini/i.test(ua)) return true;
    if (coarse && width > 0 && width <= 820) return true;
    return false;
  }

  function isStandalone(info) {
    info = info || {};
    return !!(info.standalone || info.displayMode === "standalone" || info.displayMode === "fullscreen" || info.displayMode === "minimal-ui");
  }

  function weakDevice(info) {
    info = info || {};
    var mem = info.deviceMemory;
    var cores = Number(info.hardwareConcurrency) || 4;
    if (typeof mem === "number" && mem < 4) return true;
    if (cores < 4) return true;
    /* iOS Safari hides deviceMemory, so treat phones as memory-tight unless a high reading is present. */
    if (isPhoneLike(info) && (typeof mem !== "number" || mem <= 4)) return true;
    return false;
  }

  function phoneMode(info) {
    info = info || {};
    var phone = isPhoneLike(info);
    var ios = isIOS(info.ua, info.platform, info.maxTouchPoints);
    var android = isAndroid(info.ua);
    var weak = weakDevice(info);
    return {
      on: phone,
      ios: ios,
      android: android,
      weak: weak,
      isolated: !!info.isolated,
      standalone: isStandalone(info),
      saveData: !!info.saveData,
      recommendMinutes: phone ? 5 : 20,
      warnFileMb: phone ? 180 : 500,
      maxFileMb: 500,
      disableHeavyHelpers: phone || weak,
      generateSeconds: phone ? 15 : 30,
      generateVoice: phone && weak ? "none" : "heart"
    };
  }

  function isolationMessage(info) {
    var mode = phoneMode(info);
    if (mode.isolated) return "";
    if (mode.ios) {
      return "This iPhone browser can't run the on-device editor. Open Clip Farmer in Safari, or paste a YouTube or Twitch link to use cloud clipping.";
    }
    if (mode.android) {
      return "This browser can't run the on-device editor. Open Clip Farmer in Chrome, or paste a YouTube or Twitch link to use cloud clipping.";
    }
    return "This browser can’t run the editor. Open Clip Farmer in Chrome or Edge. A private window can block it too.";
  }

  function memoryFailMessage(info) {
    var mode = phoneMode(info);
    if (mode.on) {
      return "This phone ran out of memory on that video. Keep the tab open, try a clip under 5 minutes, paste a YouTube or Twitch link for cloud clipping, or close other apps and try again.";
    }
    return "This device ran out of memory on that video. Try a shorter clip (under 5 minutes works best on phones), or close other tabs and try again.";
  }

  function editorFailMessage(info) {
    var mode = phoneMode(info);
    if (mode.on) {
      return "The editor hit a phone browser limit. Reload, try a shorter video, or paste a YouTube or Twitch link for cloud clipping.";
    }
    return "The editor hit a browser error. Reload the page and try a shorter video. Chrome or Edge work best.";
  }

  function phoneFileNote(file, duration, info) {
    var mode = phoneMode(info);
    if (!mode.on || !file) return "";
    var mb = (Number(file.size) || 0) / (1024 * 1024);
    var notes = [];
    if (mb >= mode.warnFileMb) notes.push("This Camera Roll video is large for a phone (" + Math.round(mb) + " MB).");
    if (Number.isFinite(duration) && duration > mode.recommendMinutes * 60) {
      notes.push("Videos under " + mode.recommendMinutes + " minutes work best on phones.");
    }
    if (!notes.length) return "";
    return notes.join(" ") + " Keep this tab open. If it stalls, paste a YouTube or Twitch link instead.";
  }

  function canShareFiles(nav, file) {
    if (!nav || typeof nav.share !== "function" || typeof nav.canShare !== "function" || !file) return false;
    try {
      return !!nav.canShare({ files: [file] });
    } catch (error) {
      return false;
    }
  }

  function cachePolicy(pathname) {
    var path = str(pathname);
    if (path.indexOf("/api/") === 0 || path === "/api") return "bypass";
    if (path.indexOf("/download/") === 0) return "bypass";
    if (path === "/admin" || path.indexOf("/admin") === 0 || path === "/admin.html") return "bypass";
    if (path.indexOf("/login") === 0 || path.indexOf("/signup") === 0 || path.indexOf("/dashboard") === 0 || path.indexOf("/settings") === 0) return "bypass";
    return "network-first";
  }

  function installKind(info) {
    var mode = phoneMode(info);
    if (mode.standalone) return "installed";
    if (mode.ios) return "ios";
    if (mode.android || mode.on) return "android";
    return "desktop";
  }

  function installSteps(kind) {
    if (kind === "ios") {
      return [
        "Tap the Share button in Safari.",
        "Tap Add to Home Screen, then Add."
      ];
    }
    if (kind === "android") {
      return [
        "Tap Install if Chrome offers it, or open the Chrome menu.",
        "Tap Install app or Add to Home screen."
      ];
    }
    if (kind === "installed") {
      return ["Clip Farmer is already on this home screen. Open it from the icon for a full-screen app."];
    }
    return [
      "On a phone, open this site in Safari or Chrome.",
      "Add it to your Home Screen for a full-screen app."
    ];
  }

  function phoneTips() {
    return [
      "Pick a video from Camera Roll, or paste a YouTube or Twitch link.",
      "Keep this tab open while a clip is made. Videos under 5 minutes are quickest.",
      "When a clip is ready, tap Save to Phone / Share to send it to Photos, Instagram Reels, or YouTube Shorts."
    ];
  }

  function shareLabel(info) {
    return phoneMode(info).on ? "Save to Phone / Share" : "Share";
  }

  function phoneChatReply() {
    return "It works on phones. Add Clip Farmer to your Home Screen, pick a video from Camera Roll or paste a YouTube or Twitch link, and keep this tab open. Videos under 5 minutes are quickest. When a clip is ready, tap Save to Phone / Share.";
  }

  function readEnv(win) {
    win = win || root;
    var nav = win.navigator || {};
    var mm = typeof win.matchMedia === "function" ? win.matchMedia.bind(win) : function () { return { matches: false }; };
    var displayMode = "browser";
    if (mm("(display-mode: standalone)").matches) displayMode = "standalone";
    else if (mm("(display-mode: fullscreen)").matches) displayMode = "fullscreen";
    else if (mm("(display-mode: minimal-ui)").matches) displayMode = "minimal-ui";
    return {
      ua: nav.userAgent || "",
      platform: nav.platform || "",
      maxTouchPoints: nav.maxTouchPoints || 0,
      width: win.innerWidth || 0,
      coarse: mm("(pointer: coarse)").matches,
      deviceMemory: nav.deviceMemory,
      hardwareConcurrency: nav.hardwareConcurrency,
      isolated: !!win.crossOriginIsolated,
      standalone: !!nav.standalone,
      displayMode: displayMode,
      saveData: !!(nav.connection && nav.connection.saveData)
    };
  }

  root.CFPhone = {
    isIOS: isIOS,
    isAndroid: isAndroid,
    isPhoneLike: isPhoneLike,
    isStandalone: isStandalone,
    weakDevice: weakDevice,
    phoneMode: phoneMode,
    isolationMessage: isolationMessage,
    memoryFailMessage: memoryFailMessage,
    editorFailMessage: editorFailMessage,
    phoneFileNote: phoneFileNote,
    canShareFiles: canShareFiles,
    cachePolicy: cachePolicy,
    installKind: installKind,
    installSteps: installSteps,
    phoneTips: phoneTips,
    shareLabel: shareLabel,
    phoneChatReply: phoneChatReply,
    readEnv: readEnv
  };
})(typeof globalThis !== "undefined" ? globalThis : this);
