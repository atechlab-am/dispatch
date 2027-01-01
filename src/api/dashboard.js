import client from "./client.js";
export const getDashboard = () => client.get("/dashboard").then(r => r.data);
export const hideDuplicate = (key) => client.put(`/dashboard/duplicates/hidden/${key}`);
export const showDuplicateAgain = (key) => client.delete(`/dashboard/duplicates/hidden/${key}`);
