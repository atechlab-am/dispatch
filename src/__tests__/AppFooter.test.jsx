import { render, screen } from "@testing-library/react";
import AppFooter from "../AppFooter.jsx";

test("shows the attribution and the running version", () => {
  render(<AppFooter version="1.56.0" />);
  expect(screen.getByText("Built By: ATechSolutions")).toBeInTheDocument();
  expect(screen.getByText(/v1\.56\.0/)).toBeInTheDocument();
});

test("omits the version when the API didn't provide one, keeps the attribution", () => {
  render(<AppFooter version={undefined} />);
  expect(screen.getByText("Built By: ATechSolutions")).toBeInTheDocument();
  expect(screen.queryByText(/^v\d/)).not.toBeInTheDocument();
});

test("links to the GitHub repo in a new tab without leaking the opener", () => {
  render(<AppFooter version="1.56.1" />);
  const link = screen.getByRole("link", { name: "GitHub" });
  expect(link).toHaveAttribute("href", "https://github.com/atechsolutionsqc/dispatch");
  expect(link).toHaveAttribute("target", "_blank");
  expect(link.getAttribute("rel")).toContain("noopener");
});

test("is pinned to the bottom of the window and offset past the sidebar", () => {
  render(<AppFooter version="1.56.1" offsetLeft={220} />);
  const footer = screen.getByRole("contentinfo");
  expect(footer.style.position).toBe("fixed");
  expect(footer.style.bottom).toBe("0px");
  expect(footer.style.left).toBe("220px");
  expect(footer.style.textAlign).toBe("center");
});

test("version and GitHub link share the second line, below the attribution", () => {
  render(<AppFooter version="1.56.1" />);
  const lines = screen.getByRole("contentinfo").querySelectorAll(":scope > span");
  expect(lines).toHaveLength(2);
  expect(lines[0]).toHaveTextContent("Built By: ATechSolutions");
  expect(lines[1]).toHaveTextContent("v1.56.1 · GitHub");
});
