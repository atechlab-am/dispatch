// Thin footer under the staff app's page content: attribution, repo link, and the running version.
export const FOOTER_CREATED_BY = "ATechSolutions";
export const FOOTER_REPO_URL = "https://github.com/atechlab-am/dispatch";

export default function AppFooter({ version }) {
  return (
    <footer style={{ padding: "10px 28px", borderTop: "1px solid var(--dispatch-border)", background: "var(--dispatch-surface)", fontSize: 12, color: "var(--dispatch-muted)", display: "flex", justifyContent: "space-between", alignItems: "center", gap: 16, flexWrap: "wrap", flexShrink: 0 }}>
      <span>Created by {FOOTER_CREATED_BY}</span>
      <span style={{ display: "flex", gap: 16, alignItems: "center" }}>
        <a href={FOOTER_REPO_URL} target="_blank" rel="noopener noreferrer" style={{ color: "inherit", textDecoration: "underline" }}>
          GitHub
        </a>
        {version && <span>v{version}</span>}
      </span>
    </footer>
  );
}
