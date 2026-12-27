import { render, screen } from "@testing-library/react";
import { vi } from "vitest";
import { detailText, normalizeError } from "../apiError.js";
import ErrorBoundary from "../ErrorBoundary.jsx";

test("a rejected form becomes a readable sentence", () => {
  const err = { response: { data: { detail: [
    { loc: ["body", "password"], msg: "String should have at least 8 characters", type: "string_too_short" },
    { loc: ["body", "contact_email"], msg: "not a valid email address" },
  ] } } };
  expect(normalizeError(err).response.data.detail)
    .toBe("password: String should have at least 8 characters; contact email: not a valid email address");
});

test("plain text stays, anything React can't show is dropped", () => {
  expect(detailText("Email already in use")).toBe("Email already in use");
  expect(detailText({ a: 1 })).toBeUndefined();
  expect(detailText([])).toBeUndefined();
  expect(normalizeError(new Error("network")).message).toBe("network");
});

test("an error on one page shows a message, and another page works again", () => {
  const quiet = vi.spyOn(console, "error").mockImplementation(() => {});
  const Broken = () => <div>{{ not: "text" }}</div>;
  const { rerender } = render(<ErrorBoundary page="/a"><Broken /></ErrorBoundary>);
  expect(screen.getByRole("alert")).toHaveTextContent("Something went wrong");
  rerender(<ErrorBoundary page="/b"><div>fine</div></ErrorBoundary>);
  expect(screen.getByText("fine")).toBeInTheDocument();
  quiet.mockRestore();
});
