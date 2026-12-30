import { answered } from "./answered.js";
import {
  connect,
  connectedElsewhere,
  connection,
  findServer,
} from "./connection.js";
import { StudioHost } from "./studio-host.js";

/** @typedef {import("./bridge.js").Wb} Wb */
/** @typedef {import("./studio-host.js").Appearance} Appearance */

/**
 * The Buddy app's one page: it checks that the Meshy connector is connected,
 * then frames the studio UI (app.html) and answers it through StudioHost.
 */

/** How long the studio may take to load from the CDN and read what it opens on. */
const STUDIO_TIMEOUT_MS = 60_000;

const TEXT = {
  zh: {
    connectTitle: "连接 Meshy 账号",
    connectBody: "连接后即可在这里生成、查看和下载 3D 模型。",
    connect: "连接",
    loading: "正在打开 Meshy…",
    unreachableTitle: "暂时连不上 Meshy",
    unreachableBody: "Meshy 服务或网络暂时不可用，请稍后重试。",
    failedTitle: "暂时无法打开 Meshy",
    failedBody: "请确认 Meshy 3D 连接器已启用，然后重试。",
    retry: "重试",
    outside: "请在 WorkBuddy 中打开此页面。",
  },
  en: {
    connectTitle: "Connect your Meshy account",
    connectBody: "Then create, view and download 3D models here.",
    connect: "Connect",
    loading: "Opening Meshy…",
    unreachableTitle: "Can't reach Meshy right now",
    unreachableBody:
      "Meshy or the network is unavailable for now. Try again later.",
    failedTitle: "Meshy can't open right now",
    failedBody: "Check that the Meshy 3D connector is enabled, then try again.",
    retry: "Try again",
    outside: "Open this page in WorkBuddy.",
  },
};

/** @typedef {typeof TEXT.zh} Text */

/**
 * The host's theme and language, each its default where the host names none.
 *
 * @param {Wb} wb
 * @returns {Promise<Appearance>}
 */
async function readAppearance(wb) {
  // Async, so that a bridge without the method is a rejection too.
  const read = async (/** @type {"theme" | "language"} */ key) =>
    answered(wb.config.get(key));
  const [theme, language] = await Promise.all([
    read("theme").catch(() => undefined),
    read("language").catch(() => undefined),
  ]);
  const systemDark = matchMedia("(prefers-color-scheme: dark)").matches;
  return {
    theme:
      theme === "dark" || theme === "light"
        ? theme
        : systemDark
          ? "dark"
          : "light",
    locale: typeof language === "string" && language ? language : "zh-CN",
  };
}

/**
 * @param {Appearance} appearance
 * @returns {Text}
 */
function textFor({ locale }) {
  return locale?.toLowerCase().startsWith("zh") ? TEXT.zh : TEXT.en;
}

/**
 * Shows a notice in place of the studio; resolves when its button is pressed.
 *
 * @param {string} title
 * @param {string} body
 * @param {string} [action]
 * @returns {Promise<void>}
 */
function notice(title, body, action) {
  const main = document.createElement("main");
  const heading = document.createElement("h1");
  heading.textContent = title;
  const paragraph = document.createElement("p");
  paragraph.textContent = body;
  main.append(heading, paragraph);
  document.body.replaceChildren(main);
  return new Promise((resolve) => {
    if (!action) return;
    const button = document.createElement("button");
    button.textContent = action;
    button.addEventListener(
      "click",
      () => {
        button.disabled = true;
        resolve();
      },
      { once: true }
    );
    main.append(button);
  });
}

/**
 * The server's id, once the user has connected the connector.
 *
 * @param {Wb} wb
 * @param {Text} text
 * @returns {Promise<string>}
 */
async function connectedServer(wb, text) {
  for (;;) {
    try {
      void notice(text.loading, "");
      let state = await connection(wb);
      while (state !== "connected") {
        const pressed =
          state === "unreachable"
            ? notice(text.unreachableTitle, text.unreachableBody, text.retry)
            : notice(text.connectTitle, text.connectBody, text.connect);
        const watch = new AbortController();
        const before = state;
        state = await Promise.race([
          // WorkBuddy reaches for the server again only when asked to connect.
          pressed.then(() => connect(wb, before)),
          connectedElsewhere(wb, watch.signal).then(
            () => /** @type {const} */ ("connected")
          ),
        ]).finally(() => watch.abort());
        void notice(text.loading, "");
      }
      const server = await findServer(wb);
      if (server) return server;
    } catch (error) {
      console.error("[meshy] connect", error);
    }
    await notice(text.failedTitle, text.failedBody, text.retry);
  }
}

/** The studio did not open, for the reason Meshy gave. */
class RefusedError extends Error {}

/**
 * Frames the studio UI. `opened` rejects where the studio does not open.
 *
 * @param {Wb} wb
 * @param {string} server
 * @param {Appearance} appearance
 * @returns {{ host: StudioHost, opened: Promise<void> }}
 */
function openStudio(wb, server, appearance) {
  const frame = document.createElement("iframe");
  frame.title = "Meshy";
  frame.allow = "fullscreen; clipboard-write";
  /** @type {PromiseWithResolvers<void>} */
  const { promise, resolve, reject } = Promise.withResolvers();
  const host = new StudioHost({
    wb,
    server,
    appearance,
    post: (message) =>
      // The frame is this package's own page. A custom scheme's origin may
      // serialize as "null", which postMessage takes for no origin.
      frame.contentWindow?.postMessage(message, "*"),
    openWindow: (url) => window.open(url, "_blank", "noopener"),
    opened: resolve,
    openFailed: (reason) =>
      reject(reason ? new RefusedError(reason) : new Error("not opened")),
  });
  window.addEventListener("message", (event) => {
    if (frame.contentWindow && event.source === frame.contentWindow) {
      void host.receive(event.data);
    }
  });
  frame.src = "./app.html";
  document.body.replaceChildren(frame);
  return { host, opened: answered(promise, STUDIO_TIMEOUT_MS) };
}

async function main() {
  const { wb } = /** @type {Window & { wb?: Wb }} */ (window);
  if (!wb) {
    void notice("Meshy", `${TEXT.zh.outside} ${TEXT.en.outside}`);
    return;
  }
  /** @type {StudioHost | undefined} */
  let host;
  // WorkBuddy announces no theme or language change: read them again whenever
  // the user comes back to the page.
  const refresh = async () => host?.setAppearance(await readAppearance(wb));
  window.addEventListener("focus", () => void refresh());

  let text = textFor({ theme: "light", locale: navigator.language });
  try {
    await answered(wb.ready({ onActivated: () => void refresh() }));
    const appearance = await readAppearance(wb);
    document.documentElement.style.colorScheme = appearance.theme;
    text = textFor(appearance);
    const server = await connectedServer(wb, text);
    const studio = openStudio(wb, server, appearance);
    host = studio.host;
    await studio.opened;
  } catch (error) {
    console.error("[meshy] open", error);
    await (error instanceof RefusedError
      ? notice(text.failedTitle, error.message, text.retry)
      : notice(text.unreachableTitle, text.unreachableBody, text.retry));
    // WorkBuddy's bridge starts once per page: one that failed stays failed.
    location.reload();
  }
}

void main();
