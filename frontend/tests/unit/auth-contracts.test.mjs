import assert from "node:assert/strict";
import fs from "node:fs";
import { describe, it } from "node:test";
import { importFresh, installBrowserMocks } from "./helpers/dom-mock.mjs";

const validationBundle = process.env.CE_UNIT_VALIDATION_BUNDLE || "";
const authStoreBundle = process.env.CE_UNIT_AUTHSTORE_BUNDLE || "";
const strictMode = process.env.CE_UNIT_STRICT === "1";

const hasValidation = Boolean(validationBundle && fs.existsSync(validationBundle));
const hasAuthStore = Boolean(authStoreBundle && fs.existsSync(authStoreBundle));

if (!hasValidation) {
  console.log("BLOCKED_WAITING_FOR_M1: frontend/src/features/auth/validation.ts");
}
if (!hasAuthStore) {
  console.log("BLOCKED_WAITING_FOR_M1: frontend/src/features/auth/authStore.ts");
}

function getStore(mod) {
  const store =
    mod.useAuthStore ??
    mod.authStore ??
    mod.default ??
    Object.values(mod).find(
      (v) => v && typeof v.getState === "function" && typeof v.setState === "function",
    );
  assert.ok(store, "authStore.ts phải export Zustand store có getState()");
  return store;
}

describe("Contract: features/auth/validation.ts", () => {
  it("validateEmail accepts valid emails and rejects invalid/empty formats", {
    skip: !hasValidation && !strictMode ? "BLOCKED_WAITING_FOR_M1: validation.ts missing" : false,
  }, async () => {
    if (!hasValidation) {
      assert.fail("BLOCKED_WAITING_FOR_M1: frontend/src/features/auth/validation.ts missing");
    }
    const v = await importFresh(validationBundle, "val_email");

    assert.equal(v.validateEmail("admin@acme.vn"), null);
    assert.equal(v.validateEmail("user.name+ci@sub.domain.co"), null);

    const invalidInputs = [
      "",
      "   ",
      "plainaddress",
      "@acme.vn",
      "user@",
      "user@domain",
      "a b@acme.vn",
      "a..b@acme.vn",
    ];
    for (const bad of invalidInputs) {
      const err = v.validateEmail(bad);
      assert.equal(typeof err, "string", `Expected error string for email: ${JSON.stringify(bad)}`);
      assert.ok(err.trim().length > 0);
    }
  });

  it("evaluatePasswordStrength returns 5 checks and score 0..4", {
    skip: !hasValidation && !strictMode ? "BLOCKED_WAITING_FOR_M1: validation.ts missing" : false,
  }, async () => {
    if (!hasValidation) {
      assert.fail("BLOCKED_WAITING_FOR_M1: frontend/src/features/auth/validation.ts missing");
    }
    const v = await importFresh(validationBundle, "val_strength");

    const empty = v.evaluatePasswordStrength("");
    assert.equal(empty.score, 0);
    assert.equal(typeof empty.label, "string");
    assert.ok(empty.label.length > 0);
    assert.deepEqual(empty.checks, {
      minLength: false,
      upper: false,
      lower: false,
      digit: false,
      symbol: false,
    });

    const weak = v.evaluatePasswordStrength("abc");
    assert.ok(weak.score <= 1);
    assert.equal(weak.checks.lower, true);
    assert.equal(weak.checks.minLength, false);

    const medium = v.evaluatePasswordStrength("Abcdefgh");
    assert.equal(medium.checks.minLength, true);
    assert.equal(medium.checks.upper, true);
    assert.equal(medium.checks.lower, true);
    assert.equal(medium.checks.digit, false);
    assert.equal(medium.checks.symbol, false);
    assert.ok(medium.score >= 1 && medium.score <= 3);

    const strong = v.evaluatePasswordStrength("Demo@1234");
    assert.equal(strong.score, 4);
    assert.deepEqual(strong.checks, {
      minLength: true,
      upper: true,
      lower: true,
      digit: true,
      symbol: true,
    });

    const strong2 = v.evaluatePasswordStrength("Str0ng!Pass#9");
    assert.equal(strong2.score, 4);
  });

  it("validatePassword & validateConfirmPassword enforce policy and match", {
    skip: !hasValidation && !strictMode ? "BLOCKED_WAITING_FOR_M1: validation.ts missing" : false,
  }, async () => {
    if (!hasValidation) {
      assert.fail("BLOCKED_WAITING_FOR_M1: frontend/src/features/auth/validation.ts missing");
    }
    const v = await importFresh(validationBundle, "val_pwd");

    assert.equal(v.validatePassword("Demo@1234"), null);
    assert.equal(v.validatePassword("Ab1@xyzw"), null);

    for (const bad of ["", "123", "Ab1!", "Ab1@xyz", "abcdefgh", "ABCDEFGH1"]) {
      const err = v.validatePassword(bad);
      assert.equal(typeof err, "string", `Expected password error for ${JSON.stringify(bad)}`);
      assert.ok(err.length > 0);
    }

    assert.equal(v.validateConfirmPassword("Demo@1234", "Demo@1234"), null);
    assert.equal(typeof v.validateConfirmPassword("Demo@1234", ""), "string");
    assert.equal(typeof v.validateConfirmPassword("Demo@1234", "Demo@1235"), "string");
  });

  it("validateRequiredText enforces non-empty trimmed value and minLen", {
    skip: !hasValidation && !strictMode ? "BLOCKED_WAITING_FOR_M1: validation.ts missing" : false,
  }, async () => {
    if (!hasValidation) {
      assert.fail("BLOCKED_WAITING_FOR_M1: frontend/src/features/auth/validation.ts missing");
    }
    const v = await importFresh(validationBundle, "val_req");

    assert.equal(v.validateRequiredText("Nguyễn Văn An", "Họ và tên"), null);
    assert.equal(typeof v.validateRequiredText("", "Họ và tên"), "string");
    assert.equal(typeof v.validateRequiredText("   ", "Họ và tên"), "string");
    assert.equal(typeof v.validateRequiredText("ab", "Tên workspace", 3), "string");
    assert.equal(v.validateRequiredText("abc", "Tên workspace", 3), null);
  });

  it("slugifyTenant normalizes Vietnamese diacritics, đ/Đ, punctuation, and empty string", {
    skip: !hasValidation && !strictMode ? "BLOCKED_WAITING_FOR_M1: validation.ts missing" : false,
  }, async () => {
    if (!hasValidation) {
      assert.fail("BLOCKED_WAITING_FOR_M1: frontend/src/features/auth/validation.ts missing");
    }
    const v = await importFresh(validationBundle, "val_slug");

    assert.equal(v.slugifyTenant("Acme Corp"), "acme-corp");
    assert.equal(v.slugifyTenant("Công ty Ánh Dương"), "cong-ty-anh-duong");
    assert.equal(v.slugifyTenant("Đất Việt Tech"), "dat-viet-tech");
    const cleaned = v.slugifyTenant("  --Foo   Bar & Baz!!  ");
    assert.equal(cleaned, "foo-bar-baz");
    assert.match(cleaned, /^[a-z0-9-]+$/);
    assert.equal(v.slugifyTenant(""), "");
  });

  it("validateOtp validates exact 6-digit OTP strings", {
    skip: !hasValidation && !strictMode ? "BLOCKED_WAITING_FOR_M1: validation.ts missing" : false,
  }, async () => {
    if (!hasValidation) {
      assert.fail("BLOCKED_WAITING_FOR_M1: frontend/src/features/auth/validation.ts missing");
    }
    const v = await importFresh(validationBundle, "val_otp");

    assert.equal(v.validateOtp("123456"), null);
    assert.equal(v.validateOtp("000000"), null);
    for (const bad of ["", "12345", "1234567", "12ab56", "123 45"]) {
      const err = v.validateOtp(bad);
      assert.equal(typeof err, "string", `Expected OTP error for ${JSON.stringify(bad)}`);
      assert.ok(err.length > 0);
    }
  });
});

describe("Contract: features/auth/authStore.ts", () => {
  it("initializes seeded demo users (admin@acme.vn & dev@acme.vn) with null session", {
    skip: !hasAuthStore && !strictMode ? "BLOCKED_WAITING_FOR_M1: authStore.ts missing" : false,
  }, async () => {
    if (!hasAuthStore) {
      assert.fail("BLOCKED_WAITING_FOR_M1: frontend/src/features/auth/authStore.ts missing");
    }
    installBrowserMocks();
    const mod = await importFresh(authStoreBundle, "auth_seed");
    const state = getStore(mod).getState();

    assert.equal(state.session, null);
    assert.ok(Array.isArray(state.users));
    const admin = state.users.find((u) => u.email === "admin@acme.vn");
    const dev = state.users.find((u) => u.email === "dev@acme.vn");
    assert.equal(admin?.role, "admin");
    assert.equal(dev?.role, "developer");
    assert.ok(Array.isArray(state.tokens));
    assert.ok(Array.isArray(state.sessions));
    assert.ok(["starter", "pro", "teams", "enterprise"].includes(state.selectedPlan));
    assert.ok(["monthly", "annual"].includes(state.billingCycle));
  });

  it("login, loginDemo, and logout manage session cleanly", {
    skip: !hasAuthStore && !strictMode ? "BLOCKED_WAITING_FOR_M1: authStore.ts missing" : false,
  }, async () => {
    if (!hasAuthStore) {
      assert.fail("BLOCKED_WAITING_FOR_M1: frontend/src/features/auth/authStore.ts missing");
    }
    const mocks = installBrowserMocks();
    const mod = await importFresh(authStoreBundle, "auth_login");
    const store = getStore(mod);

    const badPass = await store.getState().login("admin@acme.vn", "Wrong@1234");
    assert.equal(badPass.ok, false);
    assert.equal(store.getState().session, null);

    const badUser = await store.getState().login("unknown@acme.vn", "Demo@1234");
    assert.equal(badUser.ok, false);
    assert.equal(store.getState().session, null);

    const okLogin = await store.getState().login("  Admin@ACME.VN ", "Demo@1234", true);
    assert.equal(okLogin.ok, true);
    assert.equal(store.getState().session?.email, "admin@acme.vn");
    assert.equal(store.getState().session?.role, "admin");
    assert.ok(mocks.localStorage.getItem("ce.auth.session"));

    await store.getState().logout();
    assert.equal(store.getState().session, null);
    assert.equal(mocks.localStorage.getItem("ce.auth.session"), null);

    await store.getState().loginDemo("developer");
    assert.equal(store.getState().session?.email, "dev@acme.vn");
    assert.equal(store.getState().session?.role, "developer");

    await store.getState().loginDemo("admin");
    assert.equal(store.getState().session?.email, "admin@acme.vn");
    assert.equal(store.getState().session?.role, "admin");
  });

  it("register creates new tenant user and rejects duplicate emails", {
    skip: !hasAuthStore && !strictMode ? "BLOCKED_WAITING_FOR_M1: authStore.ts missing" : false,
  }, async () => {
    if (!hasAuthStore) {
      assert.fail("BLOCKED_WAITING_FOR_M1: frontend/src/features/auth/authStore.ts missing");
    }
    installBrowserMocks();
    const mod = await importFresh(authStoreBundle, "auth_register");
    const store = getStore(mod);

    const res = await store.getState().register({
      name: "Nguyễn Beta",
      email: "newdev@beta.vn",
      companyName: "Công ty Beta",
      password: "NewUser@2026",
      plan: "teams",
    });
    assert.equal(res.ok, true);
    assert.equal(store.getState().session?.email, "newdev@beta.vn");
    assert.equal(store.getState().session?.tenantSlug, "cong-ty-beta");
    assert.equal(store.getState().selectedPlan, "teams");
    assert.ok(store.getState().users.some((u) => u.email === "newdev@beta.vn"));

    const dup = await store.getState().register({
      name: "Duplicate Admin",
      email: "admin@acme.vn",
      companyName: "Fake Acme",
      password: "NewUser@2026",
    });
    assert.equal(dup.ok, false);
    const adminCount = store.getState().users.filter((u) => u.email === "admin@acme.vn").length;
    assert.equal(adminCount, 1);
  });

  it("resetPassword, updateProfile, changePassword, and toggleMfa enforce security rules and persist to localStorage", {
    skip: !hasAuthStore && !strictMode ? "BLOCKED_WAITING_FOR_M1: authStore.ts missing" : false,
  }, async () => {
    if (!hasAuthStore) {
      assert.fail("BLOCKED_WAITING_FOR_M1: frontend/src/features/auth/authStore.ts missing");
    }
    const mocks = installBrowserMocks();
    const mod = await importFresh(authStoreBundle, "auth_security");
    const store = getStore(mod);

    const unknownReset = await store.getState().resetPassword("nobody@acme.vn", "NewDemo@999");
    assert.equal(unknownReset.ok, false);

    const devReset = await store.getState().resetPassword("dev@acme.vn", "NewDemo@999");
    assert.equal(devReset.ok, true);

    const usersAfterResetRaw = mocks.localStorage.getItem("ce.auth.users");
    assert.ok(usersAfterResetRaw, "resetPassword must persist ce.auth.users in localStorage");
    const usersAfterReset = JSON.parse(usersAfterResetRaw);
    const devAfterReset = usersAfterReset.find((u) => u.email === "dev@acme.vn");
    assert.ok(devAfterReset, "ce.auth.users must still include dev@acme.vn");

    // Mô phỏng reload sau resetPassword: phải đăng nhập được bằng mật khẩu mới từ localStorage
    const storeRehydratedReset = getStore(await importFresh(authStoreBundle, "auth_security_rehydrate_reset"));
    assert.equal((await storeRehydratedReset.getState().login("dev@acme.vn", "Demo@1234")).ok, false);
    assert.equal((await storeRehydratedReset.getState().login("dev@acme.vn", "NewDemo@999")).ok, true);

    await storeRehydratedReset.getState().updateProfile({ name: "Trần Đăng Updated", tenantName: "Acme VN Pro" });
    assert.equal(storeRehydratedReset.getState().session?.name, "Trần Đăng Updated");
    assert.equal(storeRehydratedReset.getState().session?.tenantName, "Acme VN Pro");
    const usersAfterProfile = JSON.parse(mocks.localStorage.getItem("ce.auth.users"));
    assert.equal(usersAfterProfile.find((u) => u.email === "dev@acme.vn")?.name, "Trần Đăng Updated");

    const storeRehydratedProfile = getStore(await importFresh(authStoreBundle, "auth_security_rehydrate_profile"));
    assert.equal(storeRehydratedProfile.getState().session?.name, "Trần Đăng Updated");
    assert.equal(storeRehydratedProfile.getState().session?.tenantName, "Acme VN Pro");
    assert.equal(
      storeRehydratedProfile.getState().users.find((u) => u.email === "dev@acme.vn")?.name,
      "Trần Đăng Updated",
    );

    const badChange = await storeRehydratedProfile.getState().changePassword("Wrong@000", "Changed@1234");
    assert.equal(badChange.ok, false);

    const okChange = await storeRehydratedProfile.getState().changePassword("NewDemo@999", "Changed@1234");
    assert.equal(okChange.ok, true);

    await storeRehydratedProfile.getState().logout();
    const storeRehydratedChPwd = getStore(await importFresh(authStoreBundle, "auth_security_rehydrate_chpwd"));
    assert.equal((await storeRehydratedChPwd.getState().login("dev@acme.vn", "NewDemo@999")).ok, false);
    assert.equal((await storeRehydratedChPwd.getState().login("dev@acme.vn", "Changed@1234")).ok, true);

    const codes = await storeRehydratedChPwd.getState().toggleMfa(true);
    assert.ok(Array.isArray(codes) && codes.length > 0);
    const usersAfterMfaOn = JSON.parse(mocks.localStorage.getItem("ce.auth.users"));
    assert.equal(usersAfterMfaOn.find((u) => u.email === "dev@acme.vn")?.mfaEnabled, true);

    await storeRehydratedChPwd.getState().logout();
    const storeRehydratedMfa = getStore(await importFresh(authStoreBundle, "auth_security_rehydrate_mfa"));
    const mfaPrompt = await storeRehydratedMfa.getState().login("dev@acme.vn", "Changed@1234");
    assert.equal(mfaPrompt.ok, true);
    assert.equal(mfaPrompt.mfaRequired, true);
    assert.equal(storeRehydratedMfa.getState().session, null);

    const mfaDone = await storeRehydratedMfa.getState().completeMfaLogin("dev@acme.vn", "123456");
    assert.equal(mfaDone.ok, true);
    assert.equal(storeRehydratedMfa.getState().session?.email, "dev@acme.vn");

    await storeRehydratedMfa.getState().toggleMfa(false);
    const usersAfterMfaOff = JSON.parse(mocks.localStorage.getItem("ce.auth.users"));
    assert.equal(usersAfterMfaOff.find((u) => u.email === "dev@acme.vn")?.mfaEnabled, false);
    const storeRehydratedMfaOff = getStore(await importFresh(authStoreBundle, "auth_security_rehydrate_mfa_off"));
    assert.equal(
      storeRehydratedMfaOff.getState().users.find((u) => u.email === "dev@acme.vn")?.mfaEnabled,
      false,
    );
  });

  it("createToken, revokeToken, revokeSession, setPlan, and localStorage rehydration work end-to-end", {
    skip: !hasAuthStore && !strictMode ? "BLOCKED_WAITING_FOR_M1: authStore.ts missing" : false,
  }, async () => {
    if (!hasAuthStore) {
      assert.fail("BLOCKED_WAITING_FOR_M1: frontend/src/features/auth/authStore.ts missing");
    }
    const mocks = installBrowserMocks();
    const mod1 = await importFresh(authStoreBundle, "auth_tokens_1");
    const store1 = getStore(mod1);

    await store1.getState().loginDemo("admin");
    const created = await store1.getState().createToken("CI Sync", "read:graph");
    assert.ok(created.token?.id);
    assert.ok(created.secret?.startsWith("ce_mcp_live_"));
    assert.ok(store1.getState().tokens.some((t) => t.id === created.token.id));

    await store1.getState().setPlan("teams", "annual");
    assert.equal(store1.getState().selectedPlan, "teams");
    assert.equal(store1.getState().billingCycle, "annual");

    const nonCurrentSession = store1.getState().sessions.find((s) => !s.current);
    if (nonCurrentSession) {
      await store1.getState().revokeSession(nonCurrentSession.id);
      assert.equal(
        store1.getState().sessions.some((s) => s.id === nonCurrentSession.id),
        false,
      );
    }

    // Kiểm tra persistence trong localStorage và rehydrate khi reload module
    const dump = mocks.localStorage._dump();
    const authKeys = Object.keys(dump).filter((k) => k.startsWith("ce.auth"));
    assert.ok(authKeys.length >= 3);
    for (const k of authKeys) {
      assert.doesNotThrow(() => JSON.parse(dump[k]));
    }

    const mod2 = await importFresh(authStoreBundle, "auth_tokens_rehydrate");
    const store2 = getStore(mod2);
    assert.equal(store2.getState().session?.email, "admin@acme.vn");
    assert.equal(store2.getState().selectedPlan, "teams");
    assert.equal(store2.getState().billingCycle, "annual");
    assert.ok(store2.getState().tokens.some((t) => t.id === created.token.id));

    await store2.getState().revokeToken(created.token.id);
    assert.equal(
      store2.getState().tokens.some((t) => t.id === created.token.id),
      false,
    );

    // Xóa sạch localStorage -> trở về trạng thái mặc định
    mocks.reset();
    const mod3 = await importFresh(authStoreBundle, "auth_tokens_clean");
    assert.equal(getStore(mod3).getState().session, null);
  });
});
