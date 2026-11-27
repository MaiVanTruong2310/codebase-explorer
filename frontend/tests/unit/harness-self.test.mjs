import assert from "node:assert/strict";
import fs from "node:fs";
import { createRequire } from "node:module";
import path from "node:path";
import { describe, it } from "node:test";
import { importFresh, installBrowserMocks } from "./helpers/dom-mock.mjs";

const frontendDir = process.env.CE_UNIT_FRONTEND_DIR
  ? path.resolve(process.env.CE_UNIT_FRONTEND_DIR)
  : path.resolve(import.meta.dirname, "../..");
const tmpDir = process.env.CE_UNIT_TMP_DIR;
const explorerBundle = process.env.CE_UNIT_EXPLORER_BUNDLE;

const requireFromFrontend = createRequire(path.join(frontendDir, "package.json"));
const esbuild = requireFromFrontend("esbuild");

describe("Unit Harness & Explorer Store Self-Tests", () => {
  it("esbuild compiles TypeScript + zustand persist and isolates state across ?case= reloads", async () => {
    assert.ok(tmpDir && fs.existsSync(tmpDir), "CE_UNIT_TMP_DIR phải tồn tại");

    const mocks = installBrowserMocks();
    const srcTs = path.join(tmpDir, "self-persist-fixture.ts");
    const outMjs = path.join(tmpDir, "self-persist-fixture.mjs");

    fs.writeFileSync(
      srcTs,
      `
import { create } from "zustand";
import { createJSONStorage, persist } from "zustand/middleware";

interface CounterState {
  count: number;
  label: string;
  inc: () => void;
  setLabel: (label: string) => void;
}

export const useCounterStore = create<CounterState>()(
  persist(
    (set) => ({
      count: 0,
      label: "init",
      inc: () => set((s) => ({ count: s.count + 1 })),
      setLabel: (label) => set({ label }),
    }),
    {
      name: "ce.test.counter",
      storage: createJSONStorage(() => localStorage),
    },
  ),
);
`,
      "utf8",
    );

    await esbuild.build({
      entryPoints: [srcTs],
      outfile: outMjs,
      bundle: true,
      format: "esm",
      platform: "node",
      target: "node24",
      nodePaths: [path.join(frontendDir, "node_modules")],
      define: {
        "import.meta.env": JSON.stringify({ MODE: "test", DEV: false, PROD: false }),
      },
    });

    const mod1 = await importFresh(outMjs, "persist_1");
    assert.equal(mod1.useCounterStore.getState().count, 0);
    mod1.useCounterStore.getState().inc();
    mod1.useCounterStore.getState().setLabel("updated");

    const rawPersisted = mocks.localStorage.getItem("ce.test.counter");
    assert.ok(rawPersisted, "localStorage phải chứa trạng thái đã persist");
    const parsed = JSON.parse(rawPersisted);
    assert.equal(parsed.state.count, 1);
    assert.equal(parsed.state.label, "updated");

    // Nạp lại trong khi giữ localStorage -> phải hydrate lại
    const mod2 = await importFresh(outMjs, "persist_2_rehydrate");
    assert.equal(mod2.useCounterStore.getState().count, 1);
    assert.equal(mod2.useCounterStore.getState().label, "updated");

    // Xóa localStorage và nạp lại -> phải quay về giá trị mặc định
    mocks.reset();
    const mod3 = await importFresh(outMjs, "persist_3_clean");
    assert.equal(mod3.useCounterStore.getState().count, 0);
    assert.equal(mod3.useCounterStore.getState().label, "init");
  });

  it("bundles and exercises frontend/src/state/explorer.ts (ancestors + useExplorer)", async () => {
    assert.ok(
      explorerBundle && fs.existsSync(explorerBundle),
      "CE_UNIT_EXPLORER_BUNDLE phải được run-unit.mjs biên dịch",
    );

    installBrowserMocks();
    const mod = await importFresh(explorerBundle, "explorer_state");

    assert.deepEqual(mod.ancestors("pkg/a.py::Foo.bar"), [
      ".",
      "pkg",
      "pkg/a.py",
      "pkg/a.py::Foo",
    ]);
    assert.deepEqual(mod.ancestors("mcp:resource:server://info"), ["."]);

    const store = mod.useExplorer;
    assert.equal(store.getState().repoId, null);

    store.getState().openRepo("repo-demo-1");
    assert.equal(store.getState().repoId, "repo-demo-1");
    assert.equal(store.getState().view, "graph");

    store.getState().select("pkg/a.py::Foo.bar");
    assert.equal(store.getState().nodeId, "pkg/a.py::Foo.bar");
    assert.equal(store.getState().expanded.has("pkg/a.py"), true);
    assert.equal(store.getState().expanded.has("pkg/a.py::Foo"), true);

    store.getState().toggle("pkg");
    const hasPkgAfterToggle = store.getState().expanded.has("pkg");
    assert.equal(hasPkgAfterToggle, false);

    store.getState().collapseAll();
    assert.equal(store.getState().expanded.size, 0);
  });
});
