// Small progressive enhancements. Every page works without this file.
(function () {
  // Read the question aloud with the phone's own voice (nothing is sent anywhere).
  document.querySelectorAll("[data-say]").forEach(function (b) {
    if (!("speechSynthesis" in window)) { b.hidden = true; return; }
    b.addEventListener("click", function () {
      var u = new SpeechSynthesisUtterance(document.getElementById(b.dataset.say).innerText);
      u.lang = b.dataset.lang || "mr-IN";
      window.speechSynthesis.cancel();
      window.speechSynthesis.speak(u);
    });
  });
  // One tap, one submit: stop double taps on slow connections.
  document.querySelectorAll("form").forEach(function (f) {
    f.addEventListener("submit", function () {
      setTimeout(function () { f.querySelectorAll("button").forEach(function (b) { b.disabled = true; }); }, 0);
    });
  });
  // Browser-fill progress.
  var job = document.querySelector("[data-job-url]");
  if (job) {
    var box = job.querySelector("[data-job-text]");
    var tick = function () {
      fetch(job.dataset.jobUrl, { credentials: "same-origin" }).then(function (r) { return r.json(); }).then(function (s) {
        box.textContent = s.text;
        if (s.redirect) { location.href = s.redirect; return; }
        setTimeout(tick, 2000);
      }).catch(function () { setTimeout(tick, 4000); });
    };
    tick();
  }
})();
