import client, { getRefreshToken } from "./client.js";

export const listUsers = () =>
  client.get("/users").then((r) => r.data);

// Names of all staff, for assigning and showing who does what. Open to technicians, unlike listUsers.
export const listUserNames = () =>
  client.get("/users/names").then((r) => r.data);

export const createUser = (data) =>
  client.post("/users", data).then((r) => r.data);

export const updateUser = (id, data) =>
  client.put(`/users/${id}`, data).then((r) => r.data);

export const deactivateUser = (id) =>
  client.delete(`/users/${id}`);

// Sends this session's refresh token so the server keeps it and signs out the other sessions.
export const changeOwnPassword = (current_password, new_password) =>
  client.put("/users/me/password", { current_password, new_password, refresh_token: getRefreshToken() });
