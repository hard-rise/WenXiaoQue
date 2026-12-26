export function authRequest(action, { email = "", password = "", token = "" }) {
  switch (action) {
    case "login":
    case "register":
      return { path: `/auth/${action}/`, body: { email, password } };
    case "forgot-password":
      return { path: "/auth/password-reset/", body: { email } };
    case "resend":
      return { path: "/auth/resend/", body: { email } };
    case "verify-email":
      return { path: "/auth/verify/", body: { token } };
    case "unsubscribe":
      return { path: "/unsubscribe/", body: { token } };
    case "reset-password":
      return {
        path: "/auth/password-reset/confirm/",
        body: { token, password },
      };
    default:
      throw new Error("无法识别这个操作，请重新打开页面。");
  }
}
