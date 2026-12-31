// Types only, for readers and editors: no page loads this file.

/**
 * The part of WorkBuddy's page bridge (`window.wb`, from wb.js) the shell
 * uses, as WorkBuddy's Buddy app documentation describes it. Results are
 * `unknown` where the documentation leaves their shape to the tool or the host.
 *
 * @typedef {object} Wb
 * @property {(descriptor: { onActivated?: () => void }) => Promise<unknown>} ready
 * @property {{ get(key: "theme" | "language"): Promise<unknown> }} config
 * @property {{ prepareInput(input: { content: string } | { attachments: InputAttachment[] }): Promise<unknown> }} conversations
 * @property {{
 *   states(): Promise<Record<string, ConnectorState>>,
 *   connect(id: string): Promise<ConnectResult>,
 * }} connectors
 * @property {{
 *   list(): Promise<McpServer[]>,
 *   callTool(call: { server: string, tool: string, args?: Record<string, unknown> }): Promise<unknown>,
 * }} mcp
 * @property {{ openExternal?(url: string): Promise<unknown> }} [navigation]
 *   An advanced permission, granted apart: absent until WorkBuddy grants it.
 */

/**
 * @typedef {object} ConnectorState
 * @property {"disconnected" | "connecting" | "connected"} status
 * @property {boolean} [bound] Whether an account is connected, its server reached or not.
 * @property {{ code: string, message: string }} [reason]
 *   Why it is not connected: `runtime` where the server cannot be reached.
 */

/**
 * @typedef {object} ConnectResult
 * @property {"connected" | "connecting" | "needs-auth" | "cancelled"} status
 * @property {ConnectorState} [state]
 */

/**
 * @typedef {object} McpServer
 * @property {string} id
 * @property {string} name
 * @property {boolean} allowed
 * @property {readonly { name: string }[]} [tools]
 */

/**
 * A card in the chat's input, which the user may remove.
 *
 * @typedef {object} InputAttachment
 * @property {"resource"} provider
 * @property {string} kind
 * @property {string} id
 * @property {string} label
 * @property {string} [description]
 * @property {Record<string, string>} [metadata]
 */

export {};
