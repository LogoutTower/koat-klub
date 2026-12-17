import { useEffect, useState } from "react";

const KEY = "koat-klub-install-hint";

export function InstallHint() {
  const [show, setShow] = useState(false);
  useEffect(() => {
    const ios = /iphone|ipad|ipod/i.test(navigator.userAgent);
    const nav = navigator as Navigator & { standalone?: boolean };
    const standalone = window.matchMedia("(display-mode: standalone)").matches || Boolean(nav.standalone);
    if (ios && !standalone && localStorage.getItem(KEY) !== "hide") setShow(true);
  }, []);
  if (!show) return null;
  return (
    <p className="install-hint">
      Add Koat Klub to your Home Screen from the Safari Share button.
      <button type="button" onClick={() => { localStorage.setItem(KEY, "hide"); setShow(false); }}>Dismiss</button>
    </p>
  );
}

export function registerWorker() {
  if (!("serviceWorker" in navigator)) return;
  const base = import.meta.env.BASE_URL;
  window.addEventListener("load", () => {
    navigator.serviceWorker.register(`${base}sw.js`).catch(() => undefined);
  });
}
