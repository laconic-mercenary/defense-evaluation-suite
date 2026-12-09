/* (C) %COMPANY% */
/**
 * Forensics — Hermes dashboard tab (doc/DESIGN.md §8).
 *
 * Plain IIFE, no build step. Polls /api/plugins/forensics/view every 2 s,
 * sending the case and version it already shows; the server returns HTML
 * only when either changed, so an open tooltip is not reset by a poll.
 * The HTML is rendered server-side with every evidence value escaped
 * (forensics_engine/view.py), so it is inserted as-is.
 */
(function () {
  "use strict";

  const SDK = window.__HERMES_PLUGIN_SDK__;
  if (!SDK) return;

  const { React } = SDK;
  const h = React.createElement;
  const { useState, useEffect, useRef } = SDK.hooks;

  const PLUGIN_NAME = "forensics";
  const API = "/api/plugins/forensics/view";
  const POLL_MS = 2000;
  const NO_VERSION = -1;
  const TEXT = {
    title: "Forensics",
    live: "Updates every 2 s",
    caseLabel: "case ",
    unreachable: "Cannot reach the Forensics view; retrying. ",
  };

  /** The view URL, carrying what the page already shows. */
  function viewUrl(shown) {
    if (!shown.case) return API;
    return API + "?case=" + encodeURIComponent(shown.case) + "&version=" + shown.version;
  }

  /** Poll the view route until unmounted; return the latest html, case and error. */
  function usePolledView() {
    const [state, setState] = useState({ html: "", case: null, error: null });
    const shown = useRef({ case: null, version: NO_VERSION });

    useEffect(function () {
      let stopped = false;
      let timer = null;

      function poll() {
        SDK.fetchJSON(viewUrl(shown.current))
          .then(function (data) {
            if (stopped) return;
            if (data.html !== null && data.html !== undefined) {
              shown.current = { case: data.case, version: data.version };
              setState({ html: data.html, case: data.case, error: null });
            } else {
              setState(function (s) { return s.error ? Object.assign({}, s, { error: null }) : s; });
            }
          })
          .catch(function (err) {
            if (!stopped) setState(function (s) { return Object.assign({}, s, { error: String(err) }); });
          })
          .finally(function () {
            if (!stopped) timer = setTimeout(poll, POLL_MS);
          });
      }

      poll();
      return function () { stopped = true; clearTimeout(timer); };
    }, []);

    return state;
  }

  function ForensicsPage() {
    const view = usePolledView();
    const meta = (view.case ? TEXT.caseLabel + view.case + " · " : "") + TEXT.live;
    return h("div", { className: "flex flex-col gap-3 p-4" },
      h("div", { className: "flex items-baseline gap-3" },
        h("h2", { className: "text-lg font-semibold" }, TEXT.title),
        h("span", { className: "text-xs text-muted-foreground" }, meta)),
      view.error ? h("p", { className: "text-sm text-destructive" }, TEXT.unreachable + view.error) : null,
      h("div", { dangerouslySetInnerHTML: { __html: view.html } }));
  }

  window.__HERMES_PLUGINS__.register(PLUGIN_NAME, ForensicsPage);
})();
