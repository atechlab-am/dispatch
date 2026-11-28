import { vi } from "vitest";

// The server rotates refresh tokens atomically (single use). localStorage is shared by all tabs, so a
// refresh that loses the race to another tab gets a 401 for the *old* token; the clients retry once
// with whatever token is in storage by then instead of logging the user out.
const post = vi.hoisted(() => vi.fn());
vi.mock("axios", () => {
  const instance = { interceptors: { request: { use: vi.fn() }, response: { use: vi.fn() } }, get: vi.fn(), post: vi.fn() };
  return { default: { post, create: () => instance } };
});

if (typeof globalThis.localStorage === "undefined") {
  const store = new Map();
  globalThis.localStorage = {
    getItem: (k) => (store.has(k) ? store.get(k) : null),
    setItem: (k, v) => store.set(k, String(v)),
    removeItem: (k) => store.delete(k),
    clear: () => store.clear(),
  };
}

const unauthorized = () => Object.assign(new Error("401"), { response: { status: 401 } });

describe.each([
  ["staff", "../api/client.js", "dispatch_rt", "/api/auth/refresh"],
  ["portal", "../portal/client.js", "dispatch_portal_rt", "/api/portal/auth/refresh"],
])("%s client refresh", (_name, modulePath, storageKey, url) => {
  let api;
  beforeEach(async () => {
    post.mockReset();
    localStorage.clear();
    vi.resetModules();
    localStorage.setItem(storageKey, "old-token");
    api = await import(/* @vite-ignore */ modulePath);
  });

  test("exchanges the stored refresh token and stores the rotated pair", async () => {
    post.mockResolvedValueOnce({ data: { access_token: "a2", refresh_token: "new-token" } });
    const data = await api.refreshAccessToken();
    expect(post).toHaveBeenCalledWith(url, { refresh_token: "old-token" });
    expect(data.access_token).toBe("a2");
    expect(localStorage.getItem(storageKey)).toBe("new-token");
    expect(api.getRefreshToken()).toBe("new-token");
  });

  test("if another tab already rotated the token, retries once with the one now in storage", async () => {
    post.mockImplementationOnce(async () => {
      localStorage.setItem(storageKey, "rotated-by-other-tab"); // the other tab won the race
      throw unauthorized();
    });
    post.mockResolvedValueOnce({ data: { access_token: "a3", refresh_token: "newest" } });

    const data = await api.refreshAccessToken();

    expect(post).toHaveBeenNthCalledWith(1, url, { refresh_token: "old-token" });
    expect(post).toHaveBeenNthCalledWith(2, url, { refresh_token: "rotated-by-other-tab" });
    expect(data.access_token).toBe("a3");
    expect(localStorage.getItem(storageKey)).toBe("newest");
  });

  test("a genuine 401 (token unchanged in storage) is not retried", async () => {
    post.mockRejectedValue(unauthorized());
    await expect(api.refreshAccessToken()).rejects.toThrow("401");
    expect(post).toHaveBeenCalledTimes(1);
  });

  test("gives up if the retry with the stored token is also refused", async () => {
    post.mockImplementationOnce(async () => {
      localStorage.setItem(storageKey, "other");
      throw unauthorized();
    });
    post.mockRejectedValueOnce(unauthorized());
    await expect(api.refreshAccessToken()).rejects.toThrow("401");
    expect(post).toHaveBeenCalledTimes(2);
  });

  test("non-401 errors are not retried", async () => {
    post.mockRejectedValue(Object.assign(new Error("boom"), { response: { status: 500 } }));
    await expect(api.refreshAccessToken()).rejects.toThrow("boom");
    expect(post).toHaveBeenCalledTimes(1);
  });
});
