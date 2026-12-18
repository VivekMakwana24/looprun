// Account deletion without the app: Google sign-in (Google Identity Services) gives an ID token for the web
// client, the API exchanges it for a session (POST /v1/auth/google), and DELETE /v1/me deletes the account.
// The page is served by Caddy from the same origin as the API, so no CORS is involved.
(function () {
  "use strict";

  var $ = function (id) { return document.getElementById(id); };
  var token = null;

  function status(text, isError) {
    var el = $("status");
    el.textContent = text;
    el.className = "status" + (isError ? " error" : "");
  }

  function sleep(ms) { return new Promise(function (r) { setTimeout(r, ms); }); }

  async function onCredential(response) {
    status("Signing in…");
    try {
      var r = await fetch("/v1/auth/google", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ id_token: response.credential }),
      });
      if (!r.ok) {
        status(r.status === 401 ? "Google sign-in was not accepted. Please try again." : "The server could not sign you in (" + r.status + "). Please try again later.", true);
        return;
      }
      var session = await r.json();
      token = session.access_token;
      $("who").textContent = (session.user && session.user.name) || "your account";
      $("signin").classList.add("hidden");
      $("confirm").classList.remove("hidden");
      status("");
    } catch (e) {
      status("Could not reach the server. Check your connection and try again.", true);
    }
  }

  async function deleteAccount() {
    if (!token) return;
    $("delete").disabled = true;
    $("cancel").disabled = true;
    status("Deleting your account…");
    // DELETE /v1/me answers 503 with Retry-After when the account is busy (a run is being processed); the deletion
    // is resumable, so repeating the request finishes it.
    for (var attempt = 0; attempt < 6; attempt++) {
      try {
        var r = await fetch("/v1/me", { method: "DELETE", headers: { Authorization: "Bearer " + token } });
        if (r.status === 204 || r.status === 401) {
          token = null;
          $("confirm").classList.add("hidden");
          status("Your LoopRun account has been deleted. You can close this page.");
          return;
        }
        if (r.status !== 503) break;
        var wait = parseInt(r.headers.get("Retry-After") || "5", 10);
        status("The server is busy with your account. Trying again in " + wait + " seconds…");
        await sleep(Math.min(Math.max(wait, 1), 30) * 1000);
      } catch (e) {
        await sleep(3000);
      }
    }
    status("The deletion has started but did not finish yet. Our server will finish it automatically within a few hours. You can also try again later.", true);
  }

  function setup() {
    $("sure").addEventListener("change", function () { $("delete").disabled = !this.checked; });
    $("delete").addEventListener("click", deleteAccount);
    $("cancel").addEventListener("click", function () {
      token = null;
      $("confirm").classList.add("hidden");
      $("signin").classList.remove("hidden");
      $("sure").checked = false;
      $("delete").disabled = true;
      status("Nothing was deleted.");
    });

    var tries = 0;
    (function init() {
      if (window.google && google.accounts && google.accounts.id) {
        var el = $("signin");
        google.accounts.id.initialize({ client_id: el.dataset.clientId, callback: onCredential });
        google.accounts.id.renderButton(el, { theme: "outline", size: "large", text: "signin_with" });
        return;
      }
      if (++tries > 50) {
        status("Google sign-in could not load. Check that nothing blocks accounts.google.com and reload the page.", true);
        return;
      }
      setTimeout(init, 200);
    })();
  }

  document.addEventListener("DOMContentLoaded", setup);
})();
