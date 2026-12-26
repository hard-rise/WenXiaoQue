import test from "node:test";
import assert from "node:assert/strict";
import { authRequest } from "../src/auth-flow.js";

test("email confirmation never submits an unrelated empty password", () => {
  assert.deepEqual(
    authRequest("verify-email", { token: "example-token", password: "" }),
    {
      path: "/auth/verify/",
      body: { token: "example-token" },
    },
  );
});
test("reset confirmation preserves the new password", () => {
  assert.deepEqual(
    authRequest("reset-password", {
      token: "example-token",
      password: "new-password",
    }).body,
    { token: "example-token", password: "new-password" },
  );
});
test("email-only and unsubscribe actions do not leak a typed login password", () => {
  const fields = {
    email: "reader@example.test",
    password: "private",
    token: "example-token",
  };
  for (const action of ["forgot-password", "resend"]) {
    assert.deepEqual(authRequest(action, fields).body, { email: fields.email });
  }
  assert.deepEqual(authRequest("unsubscribe", fields).body, {
    token: fields.token,
  });
});
