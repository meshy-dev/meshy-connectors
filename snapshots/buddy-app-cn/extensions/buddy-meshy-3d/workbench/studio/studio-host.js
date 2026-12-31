import { answered } from "./answered.js";

/** @typedef {import("./bridge.js").Wb} Wb */
/** @typedef {import("./bridge.js").InputAttachment} InputAttachment */

/**
 * The host's side of the MCP Apps bridge that the studio UI speaks, answered
 * with WorkBuddy's page bridge. The UI runs unchanged in a frame of the shell,
 * as it does in ChatGPT.
 */

const PROTOCOL_VERSION = "2026-01-26";
const METHOD_NOT_FOUND = -32601;
const HOST_ERROR = -32000;
/** How long a read the studio opens on may take. */
const OPENING_READ_TIMEOUT_MS = 30_000;
/** The key of a result's _meta where Meshy's server says what the UI may offer. */
const UI_FEATURES_META = "ai.meshy/ui";
/** The key of a block's _meta where the studio names a referenced asset. */
const ASSET_META = "ai.meshy/asset";

/**
 * @typedef {object} Appearance
 * @property {"light" | "dark"} theme
 * @property {string} [locale]
 */

/**
 * @typedef {object} RpcMessage
 * @property {"2.0"} jsonrpc
 * @property {number | string} [id]
 * @property {string} [method]
 * @property {Record<string, unknown>} [params]
 * @property {unknown} [result]
 * @property {{ code: number, message: string }} [error]
 */

/**
 * @typedef {object} StudioHostOptions
 * @property {Wb} wb
 * @property {string} server The MCP server's id, from `wb.mcp.list()`.
 * @property {Appearance} appearance
 * @property {(message: RpcMessage) => void} post Sends a message to the UI's frame.
 * @property {(url: string) => void} openWindow
 *   Opens a link where WorkBuddy grants the page no way of its own to.
 * @property {() => void} opened The studio has what it opens on.
 * @property {(reason: string) => void} openFailed
 *   The studio could not open, for `reason` where Meshy gave one. The UI's own
 *   error page has no way to try again, so the shell shows one that has.
 */

export class StudioHost {
  /** @param {StudioHostOptions} options */
  constructor(options) {
    /** @readonly */
    this.options = options;
    /** @private */
    this.appearance = options.appearance;
  }

  /** @param {Appearance} appearance */
  setAppearance(appearance) {
    if (
      appearance.theme === this.appearance.theme &&
      appearance.locale === this.appearance.locale
    ) {
      return;
    }
    this.appearance = appearance;
    this.notify("ui/notifications/host-context-changed", { ...appearance });
  }

  /**
   * Answers one message of the UI's. Never rejects.
   *
   * @param {unknown} data
   * @returns {Promise<void>}
   */
  async receive(data) {
    if (!isRequest(data)) return;
    const { id, method, params = {} } = data;
    if (id === undefined) {
      if (method === "ui/notifications/initialized") await this.open();
      return;
    }
    try {
      const result = await this.answer(method, params);
      this.options.post(
        result === undefined
          ? {
              jsonrpc: "2.0",
              id,
              error: {
                code: METHOD_NOT_FOUND,
                message: `Method not found: ${method}`,
              },
            }
          : { jsonrpc: "2.0", id, result }
      );
    } catch (error) {
      this.options.post({
        jsonrpc: "2.0",
        id,
        error: { code: HOST_ERROR, message: messageOf(error) },
      });
    }
  }

  /**
   * The result for `method`, or undefined where the shell has no such method.
   *
   * @private
   * @param {string} method
   * @param {Record<string, unknown>} params
   * @returns {Promise<unknown>}
   */
  async answer(method, params) {
    const { wb } = this.options;
    switch (method) {
      case "ui/initialize":
        return {
          protocolVersion: PROTOCOL_VERSION,
          hostInfo: { name: "meshy-workbuddy-app", version: "1" },
          hostCapabilities: {},
          hostContext: {
            ...this.appearance,
            displayMode: "fullscreen",
            availableDisplayModes: ["fullscreen"],
            safeAreaInsets: { top: 0, right: 0, bottom: 0, left: 0 },
            workbuddy: {},
          },
        };
      case "tools/call":
        return this.callTool(
          String(params.name),
          isRecord(params.arguments) ? params.arguments : {}
        );
      case "ui/request-display-mode":
        return { mode: "fullscreen" };
      case "ui/message":
        // WorkBuddy lets a page fill the chat's input, not send: the user does.
        await wb.conversations.prepareInput({
          content: textOf(params.content),
        });
        return {};
      case "ui/update-model-context":
        await this.reference(params.content);
        return {};
      case "ui/open-link": {
        const url = String(params.url);
        if (!url.startsWith("https://")) {
          throw new Error("Only https links can be opened");
        }
        if (wb.navigation?.openExternal) await wb.navigation.openExternal(url);
        else this.options.openWindow(url);
        return {};
      }
      default:
        return undefined;
    }
  }

  /**
   * The UI starts from the result of the tool call that opened it. No call
   * opened this page, so the shell gives it one, read from the data tools:
   * WorkBuddy opens another view for every call of a tool that has one, as
   * open_meshy_studio does, a page's own calls too.
   *
   * @private
   * @returns {Promise<void>}
   */
  async open() {
    /**
     * @param {string} tool
     * @param {Record<string, unknown>} [args]
     */
    const read = (tool, args = {}) =>
      answered(this.callTool(tool, args), OPENING_READ_TIMEOUT_MS);
    try {
      // The list is read for the kill switch alone: the studio opens without
      // it, and reads the switch again from each list it shows.
      const [list, balance, account] = await Promise.all([
        read("list_tasks", { kind: "models", page_size: 1 }).catch(
          /** @returns {Record<string, unknown>} */ () => ({ isError: true })
        ),
        read("get_balance"),
        read("get_account"),
      ]);
      const reads =
        list.isError === true ? [balance, account] : [list, balance, account];
      const refused = [balance, account].find((read) => read.isError === true);
      if (refused) {
        this.options.openFailed(textOf(refused.content));
        return;
      }
      this.notify("ui/notifications/tool-result", {
        _meta: Object.assign({}, ...reads.map((read) => read._meta)),
        structuredContent: Object.assign(
          { tasks: [] },
          ...reads.map((read) => read.structuredContent)
        ),
      });
      this.options.opened();
    } catch (error) {
      console.error("[meshy] open", error);
      this.options.openFailed("");
    }
  }

  /**
   * A reference to the user's assets, for the message the user is writing
   * now and no other. In ChatGPT the studio puts it into the draft with
   * ui/message; in WorkBuddy it still sends ui/update-model-context, which the
   * shell hands to prepareInput once, to insert the assets into the chat's
   * input as cards.
   *
   * @private
   * @param {unknown} content
   * @returns {Promise<void>}
   */
  async reference(content) {
    const attachments = attachmentsOf(content);
    if (attachments.length > 0) {
      await this.options.wb.conversations.prepareInput({ attachments });
    }
  }

  /**
   * @private
   * @param {string} tool
   * @param {Record<string, unknown>} args
   * @returns {Promise<Record<string, unknown>>}
   */
  async callTool(tool, args) {
    const { wb, server } = this.options;
    return asPageResult(await wb.mcp.callTool({ server, tool, args }));
  }

  /**
   * @private
   * @param {string} method
   * @param {unknown} params
   */
  notify(method, params) {
    this.options.post({
      jsonrpc: "2.0",
      method,
      params: /** @type {Record<string, unknown>} */ (params),
    });
  }
}

/**
 * `raw` as the UI reads a tool result. WorkBuddy promises only the raw data
 * the tool returned: a host that hands over the text alone still gives the
 * UI its data, which Meshy's server also writes there as JSON. The server
 * offers every WorkBuddy view the side panel's studio (panel_studio), which
 * has no Home and no composer; this page is the whole studio, as in ChatGPT,
 * so it takes that back. Laid out full screen, the studio then keeps its last
 * 150px free for a composer, which shell.css hangs below the tab: the two go
 * together, and neither is right without the other.
 *
 * @param {unknown} raw
 * @returns {Record<string, unknown>}
 */
function asPageResult(raw) {
  /** @type {Record<string, unknown>} */
  const result = isToolResult(raw)
    ? { ...raw }
    : typeof raw === "string"
      ? { content: [{ type: "text", text: raw }] }
      : { structuredContent: raw };
  if (result.structuredContent == null && result.isError !== true) {
    result.structuredContent = trailingJson(textOf(result.content));
  }
  const meta = isRecord(result._meta) ? result._meta : {};
  const features = meta[UI_FEATURES_META];
  if (isRecord(features)) {
    result._meta = {
      ...meta,
      [UI_FEATURES_META]: { ...features, panel_studio: false },
    };
  }
  return result;
}

/**
 * @param {unknown} value
 * @returns {value is Record<string, unknown>}
 */
function isToolResult(value) {
  return (
    isRecord(value) &&
    (Array.isArray(value.content) || "structuredContent" in value)
  );
}

/**
 * The cards of the asset blocks the UI sends.
 *
 * @param {unknown} content
 * @returns {InputAttachment[]}
 */
function attachmentsOf(content) {
  if (!Array.isArray(content)) return [];
  return content.flatMap((/** @type {unknown} */ block) => {
    const meta = isRecord(block) && isRecord(block._meta) ? block._meta : {};
    const asset = meta[ASSET_META];
    if (!isRecord(block) || !isRecord(asset)) return [];
    return {
      provider: /** @type {const} */ ("resource"),
      kind: `meshy-${String(asset.kind)}`,
      id: String(asset.task_id),
      label: String(asset.title),
      description: String(block.text),
      metadata: {
        task_id: String(asset.task_id),
        task_type: String(asset.task_type),
      },
    };
  });
}

/**
 * @param {unknown} content
 * @returns {string}
 */
function textOf(content) {
  if (!Array.isArray(content)) return "";
  return content
    .map((/** @type {unknown} */ block) =>
      isRecord(block) && typeof block.text === "string" ? block.text : ""
    )
    .filter(Boolean)
    .join("\n");
}

/**
 * Meshy's server ends a result's text with its data as JSON, after a line of
 * status.
 *
 * @param {string} text
 * @returns {unknown}
 */
function trailingJson(text) {
  const start = text.lastIndexOf("\n{");
  try {
    return JSON.parse(start === -1 ? text : text.slice(start + 1));
  } catch {
    return undefined;
  }
}

/**
 * @param {unknown} error
 * @returns {string}
 */
function messageOf(error) {
  return error instanceof Error ? error.message : String(error);
}

/**
 * @param {unknown} value
 * @returns {value is RpcMessage & { method: string }}
 */
function isRequest(value) {
  return (
    isRecord(value) &&
    value.jsonrpc === "2.0" &&
    typeof value.method === "string"
  );
}

/**
 * @param {unknown} value
 * @returns {value is Record<string, unknown>}
 */
function isRecord(value) {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}
