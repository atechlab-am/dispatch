import client from "./client.js";

export const listApiKeys  = (all = false) => client.get("/api-keys", { params: all ? { all: true } : {} }).then(r => r.data);
export const createApiKey = (data)        => client.post("/api-keys", data).then(r => r.data);
export const revokeApiKey = (id)          => client.delete(`/api-keys/${id}`);
