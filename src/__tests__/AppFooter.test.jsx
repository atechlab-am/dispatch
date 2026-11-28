import { render, screen } from "@testing-library/react";
import AppFooter from "../AppFooter.jsx";

test("shows the attribution and the running version", () => {
  render(<AppFooter version="1.56.0" />);
  expect(screen.getByText("Created by ATechSolutions")).toBeInTheDocument();
  expect(screen.getByText("v1.56.0")).toBeInTheDocument();
});

test("omits the version when the API didn't provide one, keeps the attribution", () => {
  render(<AppFooter version={undefined} />);
  expect(screen.getByText("Created by ATechSolutions")).toBeInTheDocument();
  expect(screen.queryByText(/^v\d/)).not.toBeInTheDocument();
});

test("links to the GitHub repo in a new tab without leaking the opener", () => {
  render(<AppFooter version="1.56.1" />);
  const link = screen.getByRole("link", { name: "GitHub" });
  expect(link).toHaveAttribute("href", "https://github.com/atechlab-am/dispatch");
  expect(link).toHaveAttribute("target", "_blank");
  expect(link.getAttribute("rel")).toContain("noopener");
});
