import { vi } from "vitest";

// The real axios with a stand-in for the network, to test what happens around an expired access token.
const LOGIN = { access_token: "a1", refresh_token: "r1" };

describe.each([
  ["staff", "../api/client.js", "../api/auth.js", "logout", "/auth/refresh"],
  ["portal", "../portal/client.js", "../portal/api.js", "portalLogout", "/portal/auth/refresh"],
])("%s session", (_name, clientPath, apiPath, logoutName, refreshUrl) => {
  let api, calls, answer, axios;
  beforeEach(async () => {
    vi.resetModules();
    localStorage.clear();
    axios = (await import("axios")).default;
    calls = [];
    const adapter = async (config) => {
      const call = { url: config.url, auth: config.headers.Authorization, data: config.data ? JSON.parse(config.data) : null };
      calls.push(call);
      const { status, data = {} } = answer(call);
      const response = { status, data, config, headers: {}, statusText: "" };
      if (status >= 400) throw Object.assign(new axios.AxiosError("failed", "X", config, null, response), { response });
      return response;
    };
    axios.defaults.adapter = adapter;
    api = await import(/* @vite-ignore */ clientPath);
    api.default.defaults.adapter = adapter;
    api.setTokens(LOGIN.access_token, LOGIN.refresh_token);
  });

  test("signing out ends this session only, also after the access token expired", async () => {
    answer = ({ url, auth }) => {
      if (url.endsWith(refreshUrl)) return { status: 200, data: { access_token: "a2", refresh_token: "r2" } };
      return { status: auth === "Bearer a2" ? 200 : 401 };
    };
    const { [logoutName]: logout } = await import(/* @vite-ignore */ apiPath);
    await logout();
    const logouts = calls.filter((c) => c.url.endsWith("/logout"));
    expect(logouts.map((c) => c.data.refresh_token)).toEqual(["r1", "r2"]); // the new token, not the used one
  });

  test("a refresh the server can't answer does not sign the user out", async () => {
    const onLogout = vi.fn();
    api.registerLogoutHandler(onLogout);
    answer = ({ url }) => ({ status: url.endsWith(refreshUrl) ? 502 : 401 });
    await expect(api.default.get("/x")).rejects.toMatchObject({ response: { status: 502 } });
    expect(onLogout).not.toHaveBeenCalled();
    expect(api.getRefreshToken()).toBe("r1");
  });

  test("a refused refresh does", async () => {
    const onLogout = vi.fn();
    api.registerLogoutHandler(onLogout);
    answer = () => ({ status: 401 });
    await expect(api.default.get("/x")).rejects.toMatchObject({ response: { status: 401 } });
    expect(onLogout).toHaveBeenCalled();
    expect(api.hasStoredSession()).toBe(false);
  });
});
