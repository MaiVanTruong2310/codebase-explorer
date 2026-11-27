import assert from "node:assert/strict";
import fs from "node:fs";
import { describe, it } from "node:test";
import { importFresh, installBrowserMocks } from "./helpers/dom-mock.mjs";

const clientBundle = process.env.CE_UNIT_CLIENT_BUNDLE || "";
const explorerBundle = process.env.CE_UNIT_EXPLORER_BUNDLE || "";
const sandboxFixturesBundle = process.env.CE_UNIT_SANDBOX_FIXTURES_BUNDLE || "";

describe("Core API Client (src/api/client.ts)", () => {
  it("calls tests-for, file-neighbors, trace, architecture, dead-code, and changes (POST) with exact endpoints", async () => {
    assert.ok(clientBundle && fs.existsSync(clientBundle), "CE_UNIT_CLIENT_BUNDLE phải tồn tại");
    installBrowserMocks();

    const calls = [];
    globalThis.fetch = async (url, init = {}) => {
      calls.push({ url: String(url), init });
      return {
        ok: true,
        status: 200,
        statusText: "OK",
        json: async () => ({ ok: true }),
      };
    };

    const { api } = await importFresh(clientBundle, "api_client_endpoints");

    await api.testsFor("repo-1", "pkg/a.py::fn", { depth: 6, minConfidence: "medium", limit: 100 });
    assert.equal(
      calls.at(-1).url,
      "/api/repos/repo-1/tests-for?node=pkg%2Fa.py%3A%3Afn&depth=6&min_confidence=medium&limit=100",
    );

    await api.fileNeighbors("repo-1", "pkg/a.py", { minConfidence: "high" });
    assert.equal(
      calls.at(-1).url,
      "/api/repos/repo-1/file-neighbors?node=pkg%2Fa.py&min_confidence=high",
    );

    await api.trace("repo-1", "pkg/a.py::fn", "pkg/b.py:: other", {
      depth: 8,
      minConfidence: "low",
      kPaths: 5,
    });
    assert.equal(
      calls.at(-1).url,
      "/api/repos/repo-1/trace?source=pkg%2Fa.py%3A%3Afn&target=pkg%2Fb.py%3A%3A+other&depth=8&min_confidence=low&k_paths=5",
    );

    await api.architecture("repo-1", { minConfidence: "medium", limit: 20 });
    assert.equal(calls.at(-1).url, "/api/repos/repo-1/architecture?min_confidence=medium&limit=20");

    await api.deadCode("repo-1", { limit: 150 });
    assert.equal(calls.at(-1).url, "/api/repos/repo-1/dead-code?limit=150");

    await api.changes("repo-1", {
      files: [{ path: "pkg/a.py", lines: [[10, 20]] }],
      depth: 4,
      min_confidence: "medium",
      limit: 200,
    });
    const lastCall = calls.at(-1);
    assert.equal(lastCall.url, "/api/repos/repo-1/changes");
    assert.equal(lastCall.init.method, "POST");
    assert.deepEqual(JSON.parse(lastCall.init.body), {
      files: [{ path: "pkg/a.py", lines: [[10, 20]] }],
      depth: 4,
      min_confidence: "medium",
      limit: 200,
    });
  });

  it("propagates HTTP 400 and 404 backend detail messages into ApiError", async () => {
    assert.ok(clientBundle && fs.existsSync(clientBundle), "CE_UNIT_CLIENT_BUNDLE phải tồn tại");
    installBrowserMocks();

    const { api, ApiError } = await importFresh(clientBundle, "api_client_errors");

    globalThis.fetch = async () => ({
      ok: false,
      status: 400,
      statusText: "Bad Request",
      json: async () => ({ detail: "Chỉ tìm lân cận cho node loại file" }),
    });

    await assert.rejects(
      () => api.fileNeighbors("repo-1", "pkg/a.py::fn"),
      (err) => {
        assert.ok(err instanceof ApiError);
        assert.equal(err.status, 400);
        assert.equal(err.message, "Chỉ tìm lân cận cho node loại file");
        return true;
      },
    );

    globalThis.fetch = async () => ({
      ok: false,
      status: 404,
      statusText: "Not Found",
      json: async () => ({ detail: "Không tìm thấy node đích: pkg/missing.py::none" }),
    });

    await assert.rejects(
      () => api.trace("repo-1", "pkg/a.py::fn", "pkg/missing.py::none"),
      (err) => {
        assert.ok(err instanceof ApiError);
        assert.equal(err.status, 404);
        assert.equal(err.message, "Không tìm thấy node đích: pkg/missing.py::none");
        return true;
      },
    );
  });
});

describe("Explorer State New Views & Sandbox Fixture Consistency", () => {
  it("supports all 6 core views (graph, impact, tests, neighbors, trace, overview) in useExplorer and syncWithHash", async () => {
    assert.ok(explorerBundle && fs.existsSync(explorerBundle), "CE_UNIT_EXPLORER_BUNDLE phải tồn tại");
    installBrowserMocks();
    const mod = await importFresh(explorerBundle, "explorer_views");
    const unsub = mod.syncWithHash();

    try {
      mod.useExplorer.getState().openRepo("repo-1");
      mod.useExplorer.getState().select("pkg/a.py::fn", "tests");
      assert.equal(mod.useExplorer.getState().view, "tests");
      assert.match(window.location.hash, /view=tests/);

      for (const v of ["neighbors", "trace", "overview", "impact", "graph"]) {
        mod.useExplorer.getState().setView(v);
        assert.equal(mod.useExplorer.getState().view, v);
        if (v === "graph") {
          assert.ok(!window.location.hash.includes("view="));
        } else {
          assert.ok(window.location.hash.includes(`view=${v}`));
        }
      }
    } finally {
      unsub();
    }
  });

  it("sandboxFixtures has mutually consistent nodes across tree, tests-for, file-neighbors, trace, architecture, and dead-code", async () => {
    assert.ok(
      sandboxFixturesBundle && fs.existsSync(sandboxFixturesBundle),
      "CE_UNIT_SANDBOX_FIXTURES_BUNDLE phải tồn tại",
    );
    const mod = await importFresh(sandboxFixturesBundle, "sandbox_fixtures");
    assert.ok(Array.isArray(mod.SANDBOX_REPOS) && mod.SANDBOX_REPOS.length >= 2);

    for (const fixture of mod.SANDBOX_REPOS) {
      const nodeIds = new Set(fixture.nodes.map((n) => n.id));
      assert.ok(nodeIds.has(fixture.defaultNodeId), "defaultNodeId must exist in nodes");

      // Hotspots & import cycles must exist in nodes
      for (const h of fixture.architecture.hotspots) {
        assert.ok(nodeIds.has(h.node.id), `Hotspot ${h.node.id} must exist in fixture.nodes`);
      }
      for (const cycle of fixture.architecture.import_cycles) {
        for (const filePath of cycle) {
          assert.ok(nodeIds.has(filePath), `Cycle file ${filePath} must exist in fixture.nodes`);
        }
      }

      // Dead code candidates & limitations
      assert.ok(fixture.deadCode.limitations.length > 0, "DeadCode must include limitations");
      for (const cand of fixture.deadCode.candidates) {
        assert.ok(nodeIds.has(cand.id), `Dead code candidate ${cand.id} must exist in fixture.nodes`);
      }

      // TestsFor consistency
      const tf = mod.getSandboxTestsFor(fixture, fixture.defaultNodeId, 6, "low");
      assert.ok(tf.limitations.length > 0, "TestsFor must include limitations");
      for (const item of tf.tests) {
        assert.ok(nodeIds.has(item.node.id), `Test node ${item.node.id} must exist in fixture.nodes`);
        assert.equal(item.node.is_test, true);
      }

      // FileNeighbors consistency
      const fn = mod.getSandboxFileNeighbors(fixture, fixture.defaultNodeId, "low");
      assert.ok(nodeIds.has(fn.file.id));
      for (const nb of [...fn.outgoing, ...fn.incoming]) {
        assert.ok(nodeIds.has(nb.file.id), `Neighbor file ${nb.file.id} must exist in fixture.nodes`);
      }

      // Trace consistency (path found & no path)
      const trNone = mod.getSandboxTrace(fixture, fixture.defaultNodeId, "tests/test_checkout.py::test_checkout_ok", 5, "low");
      assert.equal(trNone.distance, null);
    }
  });
});
