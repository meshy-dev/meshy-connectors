import assert from "node:assert/strict";
import { afterEach, describe, it, mock } from "node:test";

import { StudioHost } from "../../base/buddy-app/shell/studio-host.js";
import {
  advanceTimers,
  assertMatches,
  matches,
  useFakeTimers,
} from "./helpers.js";

function setup(callTool = async () => ({})) {
  const posted = [];
  const prepareInput = mock.fn(async () => ({}));
  const openWindow = mock.fn();
  const opened = mock.fn();
  const openFailed = mock.fn();
  const wb = {
    ready: async () => ({}),
    config: { get: async () => undefined },
    conversations: { prepareInput },
    connectors: {
      states: async () => ({}),
      connect: async () => ({ status: "connected" }),
    },
    mcp: { list: async () => [], callTool },
  };
  const host = new StudioHost({
    wb,
    server: "srv",
    appearance: { theme: "dark", locale: "zh-CN" },
    post: (message) => posted.push({ ...message }),
    openWindow,
    opened,
    openFailed,
  });
  const request = (method, params = {}) =>
    host.receive({ jsonrpc: "2.0", id: 1, method, params });
  return {
    host,
    wb,
    posted,
    prepareInput,
    openWindow,
    opened,
    openFailed,
    request,
  };
}

const text = (value) => [{ type: "text", text: value }];
const argumentsOf = (fn) => fn.mock.calls.map((call) => call.arguments);
const initialized = { jsonrpc: "2.0", method: "ui/notifications/initialized" };

afterEach(() => {
  mock.timers.reset();
  mock.restoreAll();
});

describe("StudioHost", () => {
  it("answers the handshake full screen, in the host's theme and language", async () => {
    const { posted, request } = setup();
    await request("ui/initialize");
    assertMatches(posted, [
      {
        id: 1,
        result: {
          hostContext: {
            theme: "dark",
            locale: "zh-CN",
            displayMode: "fullscreen",
          },
        },
      },
    ]);
  });

  it("opens the studio on the data tools, never on the tool that opens a view", async () => {
    const answers = {
      list_tasks: { tasks: [], ui_enabled: false },
      get_balance: { balance: 7 },
      get_account: { tier: "pro" },
    };
    const called = [];
    const { host, posted, opened, openFailed } = setup(async ({ tool }) => {
      called.push(tool);
      return { structuredContent: answers[tool] };
    });
    await host.receive(initialized);
    assert.ok(!called.includes("open_meshy_studio"));
    assert.equal(opened.mock.callCount(), 1);
    assert.equal(openFailed.mock.callCount(), 0);
    assertMatches(posted, [
      {
        method: "ui/notifications/tool-result",
        params: {
          structuredContent: {
            tasks: [],
            ui_enabled: false,
            balance: 7,
            tier: "pro",
          },
        },
      },
    ]);
  });

  it("opens on answers that are text alone, a status line before the data", async () => {
    const answers = {
      list_tasks: { tasks: [], ui_enabled: true },
      get_balance: { balance: 7 },
      get_account: { tier: "pro" },
    };
    const { host, posted } = setup(async ({ tool }) => ({
      content: text(`Done.\n${JSON.stringify(answers[tool])}`),
    }));
    await host.receive(initialized);
    assertMatches(posted, [
      { params: { structuredContent: { tasks: [], balance: 7, tier: "pro" } } },
    ]);
  });

  const failingLists = [
    [
      "answers an error",
      async () => ({ isError: true, content: text("busy") }),
    ],
    ["cannot be called", () => Promise.reject(new Error("timeout"))],
  ];
  for (const [name, listTasks] of failingLists) {
    it(`opens the studio when the task list ${name}`, async () => {
      const { host, posted } = setup(async ({ tool }) =>
        tool === "list_tasks"
          ? listTasks()
          : {
              structuredContent:
                tool === "get_balance" ? { balance: 7 } : { tier: "pro" },
            }
      );
      await host.receive(initialized);
      assertMatches(posted, [
        {
          params: { structuredContent: { tasks: [], balance: 7, tier: "pro" } },
        },
      ]);
      assert.ok(!matches(posted, [{ params: { isError: true } }]));
    });
  }

  it("hands the shell the reason of a read Meshy refused", async () => {
    const { host, posted, opened, openFailed } = setup(async ({ tool }) =>
      tool === "get_account"
        ? { isError: true, content: text("sign in again") }
        : { structuredContent: {} }
    );
    await host.receive(initialized);
    assert.deepEqual(argumentsOf(openFailed), [["sign in again"]]);
    assert.equal(opened.mock.callCount(), 0);
    assert.deepEqual(posted, []);
  });

  it("fails to open, rather than wait, on a read that never answers", async () => {
    useFakeTimers();
    mock.method(console, "error", () => {});
    const { host, openFailed } = setup(({ tool }) =>
      tool === "get_balance" ? new Promise(() => {}) : Promise.resolve({})
    );
    const opening = host.receive(initialized);
    await advanceTimers(30_000);
    await opening;
    assert.equal(openFailed.mock.callCount(), 1);
  });

  it("reads the data from the text where the host drops structuredContent", async () => {
    const { posted, request } = setup(async () => ({
      content: text('{"balance":7}'),
    }));
    await request("tools/call", { name: "get_balance", arguments: {} });
    assertMatches(posted, [{ result: { structuredContent: { balance: 7 } } }]);
  });

  it("keeps the server's features but not the side panel's studio", async () => {
    const { posted, request } = setup(async () => ({
      structuredContent: {},
      _meta: { "ai.meshy/ui": { upload: true, panel_studio: true } },
    }));
    await request("tools/call", { name: "get_balance" });
    assertMatches(posted, [
      {
        result: {
          _meta: { "ai.meshy/ui": { upload: true, panel_studio: false } },
        },
      },
    ]);
  });

  it("opens on the server's features but not the side panel's studio", async () => {
    const meta = {
      "ai.meshy/ui": { upload: true, panel_studio: true },
      "example/other": { kept: true },
    };
    const { host, posted } = setup(async () => ({
      structuredContent: {},
      _meta: meta,
    }));
    await host.receive(initialized);
    assert.equal(posted.length, 1);
    assert.equal(posted[0].method, "ui/notifications/tool-result");
    assert.deepEqual(posted[0].params._meta, {
      "ai.meshy/ui": { upload: true, panel_studio: false },
      "example/other": { kept: true },
    });
    assert.equal(meta["ai.meshy/ui"].panel_studio, true);
  });

  it("passes a refused call on with the host's message", async () => {
    const { posted, request } = setup(async () => {
      throw new Error("denied");
    });
    await request("tools/call", { name: "get_balance" });
    assertMatches(posted, [{ id: 1, error: { message: "denied" } }]);
  });

  it("fills the chat's input with the UI's message", async () => {
    const { prepareInput, request } = setup();
    await request("ui/message", { role: "user", content: text("做个宝箱") });
    assert.deepEqual(argumentsOf(prepareInput), [[{ content: "做个宝箱" }]]);
  });

  it("inserts the assets the user references into the chat's input once, as cards", async () => {
    const { prepareInput, request } = setup();
    const asset = {
      task_id: "t1",
      task_type: "image-to-3d",
      kind: "model",
      title: "Lotus",
    };
    await request("ui/update-model-context", {
      content: [
        {
          type: "text",
          text: "the user's model t1",
          _meta: { "ai.meshy/asset": asset },
        },
      ],
    });
    assert.deepEqual(argumentsOf(prepareInput), [
      [
        {
          attachments: [
            {
              provider: "resource",
              kind: "meshy-model",
              id: "t1",
              label: "Lotus",
              description: "the user's model t1",
              metadata: { task_id: "t1", task_type: "image-to-3d" },
            },
          ],
        },
      ],
    ]);
  });

  it("inserts nothing for a context with no asset in it", async () => {
    const { posted, prepareInput, request } = setup();
    await request("ui/update-model-context", { content: text("no asset") });
    assert.equal(prepareInput.mock.callCount(), 0);
    assertMatches(posted, [{ id: 1, result: {} }]);
  });

  it("opens links with WorkBuddy's own opener where it is granted", async () => {
    const { wb, openWindow, request } = setup();
    await request("ui/open-link", { url: "https://a.example/1" });
    assert.deepEqual(argumentsOf(openWindow), [["https://a.example/1"]]);
    const openExternal = mock.fn(async () => ({}));
    wb.navigation = { openExternal };
    await request("ui/open-link", { url: "https://a.example/2" });
    assert.deepEqual(argumentsOf(openExternal), [["https://a.example/2"]]);
    assert.equal(openWindow.mock.callCount(), 1);
  });

  it("opens nothing but https links", async () => {
    const { openWindow, posted, request } = setup();
    await request("ui/open-link", { url: "file:///etc/passwd" });
    assert.equal(openWindow.mock.callCount(), 0);
    assertMatches(posted, [{ error: {} }]);
  });

  it("answers an unknown method with an error, so the UI does not wait", async () => {
    const { posted, request } = setup();
    await request("ui/unknown");
    assertMatches(posted, [{ id: 1, error: { code: -32601 } }]);
  });

  it("tells the UI of a new theme once", () => {
    const { host, posted } = setup();
    host.setAppearance({ theme: "light", locale: "zh-CN" });
    host.setAppearance({ theme: "light", locale: "zh-CN" });
    assert.deepEqual(posted, [
      {
        jsonrpc: "2.0",
        method: "ui/notifications/host-context-changed",
        params: { theme: "light", locale: "zh-CN" },
      },
    ]);
  });
});
