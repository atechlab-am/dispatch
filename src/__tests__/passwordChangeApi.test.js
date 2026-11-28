import { vi } from "vitest";

// Changing a password signs the account out everywhere *except* the session that sent the request —
// the server identifies that session by the refresh token these calls include.
const staff = vi.hoisted(() => ({ put: vi.fn() }));
const portal = vi.hoisted(() => ({ post: vi.fn() }));
vi.mock("../api/client.js", () => ({ default: staff, getRefreshToken: () => "staff-rt" }));
vi.mock("../portal/client.js", () => ({ default: portal, getRefreshToken: () => "portal-rt" }));

import { changeOwnPassword } from "../api/users.js";
import { portalChangePassword } from "../portal/api.js";

test("staff password change sends this session's refresh token", async () => {
  staff.put.mockResolvedValue({});
  await changeOwnPassword("old-pass", "new-pass-123");
  expect(staff.put).toHaveBeenCalledWith("/users/me/password", {
    current_password: "old-pass", new_password: "new-pass-123", refresh_token: "staff-rt",
  });
});

test("portal password change sends this session's refresh token", async () => {
  portal.post.mockResolvedValue({ data: { id: 1 } });
  await portalChangePassword({ current_password: "old-pass", new_password: "new-pass-123" });
  expect(portal.post).toHaveBeenCalledWith("/portal/auth/change-password", {
    current_password: "old-pass", new_password: "new-pass-123", refresh_token: "portal-rt",
  });
});
