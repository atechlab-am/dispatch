// The API answers a rejected form (422) with a list of objects in `detail`. Pages put `detail` in a
// toast, and React can't render objects: the whole app went blank. Both API clients turn it into text.
export function detailText(detail) {
  if (Array.isArray(detail)) {
    const lines = detail.map((d) => {
      if (typeof d === "string") return d;
      if (!d?.msg) return "";
      const field = (d.loc ?? []).filter((x) => x !== "body" && x !== "query").join(" ").replace(/_/g, " ");
      return field ? `${field}: ${d.msg}` : d.msg;
    }).filter(Boolean);
    return lines.length ? lines.join("; ") : undefined;
  }
  return typeof detail === "string" ? detail : undefined;
}

export function normalizeError(err) {
  const data = err?.response?.data;
  if (data && typeof data === "object" && "detail" in data) data.detail = detailText(data.detail);
  return err;
}
