import { answered } from "./answered.js";

/** @typedef {import("./bridge.js").Wb} Wb */
/** @typedef {import("./bridge.js").ConnectorState} ConnectorState */
/** @typedef {import("./bridge.js").ConnectResult} ConnectResult */

/**
 * The Meshy connector the app works with: the key WorkBuddy's connector
 * package files Meshy's server under, which the build writes in.
 */
export const CONNECTOR_ID = "{{ mcp.server_key }}";
const OPENING_TOOL = "open_meshy_studio";

/** How long the user may take to authorize in the browser. */
const CONNECTING_TIMEOUT_MS = 120_000;
const CONNECTING_POLL_MS = 1_000;

/**
 * `unreachable`: the user's account is connected, but WorkBuddy cannot reach
 * Meshy with it. Connecting again would not help the user.
 *
 * @typedef {"connected" | "disconnected" | "unreachable"} Connection
 */

/**
 * @param {ConnectorState | undefined} state
 * @returns {Connection}
 */
function connectionOf(state) {
  if (state?.status === "connected") return "connected";
  return state?.bound && state.reason?.code === "runtime"
    ? "unreachable"
    : "disconnected";
}

/**
 * @param {Wb} wb
 * @returns {Promise<ConnectorState | undefined>}
 */
async function readState(wb) {
  return (await answered(wb.connectors.states()))[CONNECTOR_ID];
}

/**
 * @param {Wb} wb
 * @returns {Promise<Connection>}
 */
export async function connection(wb) {
  return connectionOf(await readState(wb));
}

/**
 * Asks WorkBuddy to connect. An attempt that fails while the server is down
 * may leave the connector looking never connected, so `before`, what the page
 * showed, stands unless WorkBuddy asks for the user's authorization.
 *
 * @param {Wb} wb
 * @param {Connection} before
 * @returns {Promise<Connection>}
 */
export async function connect(wb, before) {
  /** @type {ConnectResult} */
  let result;
  try {
    result = await answered(
      wb.connectors.connect(CONNECTOR_ID),
      CONNECTING_TIMEOUT_MS
    );
  } catch (error) {
    console.error("[meshy] connect", error);
    return "unreachable";
  }
  if (result.status === "connected") return "connected";
  let { state } = result;
  if (result.status === "connecting") {
    state = { status: "connecting" };
    const deadline = Date.now() + CONNECTING_TIMEOUT_MS;
    do {
      await new Promise((resolve) => setTimeout(resolve, CONNECTING_POLL_MS));
      // One failed read does not end the wait.
      state = await readState(wb).catch(() => state);
    } while (state?.status === "connecting" && Date.now() < deadline);
  }
  const after = connectionOf(state);
  if (after !== "disconnected") return after;
  // Still authorizing, which is the user's to finish: no failure to reach Meshy.
  return result.status === "needs-auth" || state?.status === "connecting"
    ? "disconnected"
    : before;
}

/**
 * Resolves once the connector is connected without the page's asking: an
 * authorization finished late in the browser, or from WorkBuddy's settings.
 *
 * @param {Wb} wb
 * @param {AbortSignal} signal
 * @returns {Promise<void>}
 */
export async function connectedElsewhere(wb, signal) {
  while (!signal.aborted) {
    await new Promise((resolve) => setTimeout(resolve, CONNECTING_POLL_MS));
    // A read that fails is no news; the next one may answer.
    const state = await readState(wb).catch(() => undefined);
    if (state?.status === "connected") return;
  }
}

/**
 * The id `wb.mcp.callTool` takes for Meshy's server. WorkBuddy names it, so it
 * is looked up, and a server that has not started lists no tools yet:
 *
 * 1. the id the app declares its MCP resource by, `connector:<key>`;
 * 2. else a server named after the connector, or whose id is its key;
 * 3. else a server that offers the studio's own tool.
 *
 * A user may have connected both Meshy sites, both offering that tool, or
 * added a server of their own under the connector's key; the first two steps
 * pick this site's connector, and so the account the page checked.
 *
 * @param {Wb} wb
 * @returns {Promise<string | null>}
 */
export async function findServer(wb) {
  const servers = (await answered(wb.mcp.list())).filter(
    (server) => server.allowed
  );
  const found =
    servers.find((server) => server.id === `connector:${CONNECTOR_ID}`) ??
    servers.find(
      (server) => server.name === CONNECTOR_ID || server.id === CONNECTOR_ID
    ) ??
    servers.find((server) =>
      server.tools?.some((tool) => tool.name === OPENING_TOOL)
    );
  return found?.id ?? null;
}
