// Footer pinned to the bottom of the window, centered over the page content (not the sidebar).
// Line 1: attribution. Line 2: running version + GitHub link.
export const FOOTER_CREATED_BY = "ATechSolutions";
export const FOOTER_REPO_URL = "https://github.com/atechsolutionsqc/dispatch";
// Reserve this much space at the bottom of the page content so the fixed footer never covers it.
export const FOOTER_HEIGHT = 42;

export default function AppFooter({ version, offsetLeft = 0 }) {
  return (
    <footer style={{ position: "fixed", bottom: 0, left: offsetLeft, right: 0, height: FOOTER_HEIGHT, boxSizing: "border-box", zIndex: 30, padding: "3px 16px", borderTop: "1px solid var(--dispatch-border)", background: "var(--dispatch-surface)", fontSize: 11, lineHeight: 1.3, color: "var(--dispatch-muted)", display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center", textAlign: "center" }}>
      <span>Built By: {FOOTER_CREATED_BY}</span>
      <span>
        <img src="/favicon.svg" alt="" width={13} height={13} style={{ verticalAlign: "-2px", marginRight: 4 }} />
        Dispatch {version && <>v{version} </>}·{" "}
        <a href={FOOTER_REPO_URL} target="_blank" rel="noopener noreferrer" style={{ color: "inherit", textDecoration: "underline" }}>
          GitHub
        </a>
      </span>
    </footer>
  );
}
