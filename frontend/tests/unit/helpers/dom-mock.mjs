import { pathToFileURL } from "node:url";

let importSeq = 0;

/** Tạo đối tượng Storage giả lập hoàn chỉnh trên bộ nhớ cho môi trường Node test. */
export function createMemoryStorage() {
  const store = new Map();

  return {
    get length() {
      return store.size;
    },
    key(index) {
      if (typeof index !== "number" || index < 0 || index >= store.size) {
        return null;
      }
      return Array.from(store.keys())[index] ?? null;
    },
    getItem(key) {
      const k = String(key);
      return store.has(k) ? store.get(k) : null;
    },
    setItem(key, value) {
      store.set(String(key), String(value));
    },
    removeItem(key) {
      store.delete(String(key));
    },
    clear() {
      store.clear();
    },
    _dump() {
      return Object.fromEntries(store.entries());
    },
  };
}

/** Cài đặt mock browser globals (window, localStorage, sessionStorage) trước khi import bundle. */
export function installBrowserMocks(options = {}) {
  const localStorage = options.localStorage ?? createMemoryStorage();
  const sessionStorage = options.sessionStorage ?? createMemoryStorage();
  const listeners = new Map();

  const locationObj = {
    href: options.href ?? "http://127.0.0.1:4173/",
    origin: "http://127.0.0.1:4173",
    protocol: "http:",
    host: "127.0.0.1:4173",
    hostname: "127.0.0.1",
    port: "4173",
    pathname: "/",
    search: "",
    hash: "",
  };

  const historyObj = {
    state: null,
    replaceState(state, _title, url) {
      this.state = state;
      if (typeof url === "string") {
        const parsed = new URL(url, locationObj.origin);
        locationObj.pathname = parsed.pathname;
        locationObj.search = parsed.search;
        locationObj.hash = parsed.hash;
        locationObj.href = parsed.href;
      }
    },
    pushState(state, _title, url) {
      this.replaceState(state, _title, url);
    },
  };

  Object.defineProperty(globalThis, "localStorage", {
    value: localStorage,
    configurable: true,
    writable: true,
  });
  Object.defineProperty(globalThis, "sessionStorage", {
    value: sessionStorage,
    configurable: true,
    writable: true,
  });

  if (typeof globalThis.window === "undefined") {
    Object.defineProperty(globalThis, "window", {
      value: globalThis,
      configurable: true,
      writable: true,
    });
  }

  globalThis.window.localStorage = localStorage;
  globalThis.window.sessionStorage = sessionStorage;
  globalThis.window.location = locationObj;
  globalThis.window.history = historyObj;

  globalThis.window.addEventListener = (type, fn) => {
    if (!listeners.has(type)) listeners.set(type, new Set());
    listeners.get(type).add(fn);
  };
  globalThis.window.removeEventListener = (type, fn) => {
    listeners.get(type)?.delete(fn);
  };
  globalThis.window.dispatchEvent = (event) => {
    const type = event?.type;
    if (!type || !listeners.has(type)) return true;
    for (const fn of listeners.get(type)) {
      fn(event);
    }
    return true;
  };

  return {
    localStorage,
    sessionStorage,
    location: locationObj,
    reset() {
      localStorage.clear();
      sessionStorage.clear();
      locationObj.pathname = "/";
      locationObj.search = "";
      locationObj.hash = "";
      locationObj.href = "http://127.0.0.1:4173/";
      listeners.clear();
    },
  };
}

/** Import lại ESM bundle với query string duy nhất để tránh cache module giữa các test. */
export async function importFresh(bundlePath, tag = "case") {
  importSeq += 1;
  const url = `${pathToFileURL(bundlePath).href}?case=${importSeq}_${tag}`;
  return import(url);
}
