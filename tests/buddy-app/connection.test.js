import assert from "node:assert/strict";
import { afterEach, describe, it, mock } from "node:test";

import {
  CONNECTOR_ID,
  connect,
  connectedElsewhere,
  connection,
  findServer,
} from "../../base/buddy-app/shell/connection.js";
import { advanceTimers, useFakeTimers } from "./helpers.js";

function wbWith(parts) {
  return {
    connectors: {
      states:
        parts.states ??
        (async () => (parts.state ? { [CONNECTOR_ID]: parts.state } : {})),
    },
    mcp: { list: async () => parts.servers ?? [] },
  };
}

afterEach(() => {
  mock.timers.reset();
  mock.restoreAll();
});

describe("connection", () => {
  const cases = [
    ["connected", { status: "connected", bound: true }, "connected"],
    ["never connected", { status: "disconnected" }, "disconnected"],
    ["unknown to WorkBuddy", undefined, "disconnected"],
    [
      "connected, its server down",
      {
        status: "disconnected",
        bound: true,
        reason: { code: "runtime", message: "522" },
      },
      "unreachable",
    ],
  ];
  for (const [name, state, expected] of cases) {
    it(`tells an account that is ${name}`, async () => {
      assert.equal(await connection(wbWith({ state })), expected);
    });
  }

  it("fails rather than wait on a WorkBuddy that never answers", async () => {
    useFakeTimers();
    const answer = connection(wbWith({ states: () => new Promise(() => {}) }));
    const failed = assert.rejects(answer, /did not answer/);
    await advanceTimers(15_000);
    await failed;
  });
});

describe("connect", () => {
  const down = {
    status: "disconnected",
    bound: true,
    reason: { code: "runtime", message: "522" },
  };
  const answering = (result, state) => {
    const wb = wbWith({ state });
    wb.connectors.connect = result;
    return wb;
  };

  const cases = [
    ["succeeds", { status: "connected" }, "disconnected", "connected"],
    [
      "finds the server down",
      { status: "cancelled", state: down },
      "disconnected",
      "unreachable",
    ],
    [
      "fails and forgets the account",
      { status: "cancelled", state: { status: "disconnected" } },
      "unreachable",
      "unreachable",
    ],
    [
      "is cancelled by the user",
      { status: "cancelled" },
      "disconnected",
      "disconnected",
    ],
    [
      "needs authorization",
      { status: "needs-auth" },
      "unreachable",
      "disconnected",
    ],
  ];
  for (const [name, result, before, expected] of cases) {
    it(`that ${name}`, async () => {
      assert.equal(
        await connect(
          answering(async () => result),
          before
        ),
        expected
      );
    });
  }

  it("tells a thrown failure from an account never connected", async () => {
    mock.method(console, "error", () => {});
    const wb = answering(() => Promise.reject(new Error("522")));
    assert.equal(await connect(wb, "disconnected"), "unreachable");
  });

  it("gives the button back where WorkBuddy never answers", async () => {
    useFakeTimers();
    mock.method(console, "error", () => {});
    const result = connect(
      answering(() => new Promise(() => {})),
      "disconnected"
    );
    await advanceTimers(120_000);
    assert.equal(await result, "unreachable");
  });

  it("waits while the user authorizes", async () => {
    useFakeTimers();
    const wb = answering(async () => ({ status: "connecting" }));
    const states = [{ status: "connecting" }, { status: "connected" }];
    wb.connectors.states = async () => ({ [CONNECTOR_ID]: states.shift() });
    const result = connect(wb, "disconnected");
    await advanceTimers(2_000);
    assert.equal(await result, "connected");
  });
});

describe("an authorization that outlasts the wait", () => {
  it("is not taken for a server that cannot be reached", async () => {
    useFakeTimers();
    const wb = wbWith({ state: { status: "connecting" } });
    wb.connectors.connect = async () => ({ status: "connecting" });
    const result = connect(wb, "unreachable");
    await advanceTimers(121_000);
    assert.equal(await result, "disconnected");
  });

  it("is noticed once it finishes, a failed read in between or not", async () => {
    useFakeTimers();
    const answers = [
      async () => ({ [CONNECTOR_ID]: { status: "connecting" } }),
      () => Promise.reject(new Error("busy")),
      async () => ({ [CONNECTOR_ID]: { status: "connected" } }),
    ];
    const noticed = connectedElsewhere(
      wbWith({ states: () => answers.shift()() }),
      new AbortController().signal
    );
    await advanceTimers(3_000);
    await noticed;
    assert.equal(answers.length, 0);
  });
});

describe("a read that fails while the user authorizes", () => {
  it("does not end the wait", async () => {
    useFakeTimers();
    const answers = [
      () => Promise.reject(new Error("busy")),
      async () => ({ [CONNECTOR_ID]: { status: "connected" } }),
    ];
    const wb = wbWith({ states: () => answers.shift()() });
    wb.connectors.connect = async () => ({ status: "connecting" });
    const result = connect(wb, "disconnected");
    await advanceTimers(2_000);
    assert.equal(await result, "connected");
  });
});

describe("findServer", () => {
  it("takes the connector's server, not another Meshy server the app may not call", async () => {
    const tools = [{ name: "open_meshy_studio" }];
    const servers = [
      { id: "custom-mcp:meshy-staging", name: "s", allowed: false, tools },
      { id: `connector:${CONNECTOR_ID}`, name: "m", allowed: true, tools },
    ];
    assert.equal(
      await findServer(wbWith({ servers })),
      `connector:${CONNECTOR_ID}`
    );
  });

  it("takes this site's connector where the other Meshy site's is connected too and listed first", async () => {
    const tools = [{ name: "open_meshy_studio" }];
    const servers = [
      { id: "connector:meshy", name: "meshy", allowed: true, tools },
      { id: `connector:${CONNECTOR_ID}`, name: CONNECTOR_ID, allowed: true, tools },
    ];
    assert.equal(
      await findServer(wbWith({ servers })),
      `connector:${CONNECTOR_ID}`
    );
  });

  it("does not take a server whose id only ends in the connector's key", async () => {
    const tools = [{ name: "open_meshy_studio" }];
    const servers = [
      { id: `custom-mcp:my-${CONNECTOR_ID}`, name: "mine", allowed: true },
      { id: "connector:y", name: "y", allowed: true, tools },
    ];
    assert.equal(await findServer(wbWith({ servers })), "connector:y");
  });

  it("takes the connector's own id where its name is another and it lists no tools yet", async () => {
    const tools = [{ name: "open_meshy_studio" }];
    const servers = [
      { id: "connector:meshy", name: "meshy", allowed: true, tools },
      { id: `connector:${CONNECTOR_ID}`, name: "Meshy 3D", allowed: true },
    ];
    assert.equal(
      await findServer(wbWith({ servers })),
      `connector:${CONNECTOR_ID}`
    );
  });

  it("takes the connector over a server the user added under its key", async () => {
    const tools = [{ name: "open_meshy_studio" }];
    const servers = [
      { id: `custom-mcp:${CONNECTOR_ID}`, name: "my server", allowed: true },
      { id: `connector:${CONNECTOR_ID}`, name: "Meshy 3D", allowed: true, tools },
    ];
    assert.equal(
      await findServer(wbWith({ servers })),
      `connector:${CONNECTOR_ID}`
    );
  });

  it("takes no server that only shares the connector's key, with no tools", async () => {
    const servers = [
      { id: `custom-mcp:${CONNECTOR_ID}`, name: "my server", allowed: true },
    ];
    assert.equal(await findServer(wbWith({ servers })), null);
  });

  it("takes the connector's server by name where it lists no tools yet", async () => {
    const servers = [
      { id: "custom-mcp:other", name: "other", allowed: true },
      { id: "connector:x", name: CONNECTOR_ID, allowed: true },
    ];
    assert.equal(await findServer(wbWith({ servers })), "connector:x");
  });
});
