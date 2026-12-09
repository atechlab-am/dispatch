import { useEffect, useState } from "react";

// Matches the breakpoint used by the @media rules in theme.css.
export const MOBILE_QUERY = "(max-width: 768px)";

const read = () =>
  typeof window !== "undefined" && typeof window.matchMedia === "function"
    ? window.matchMedia(MOBILE_QUERY).matches
    : false;

// True while the viewport is phone / small-tablet width. Updates on resize and rotation.
export default function useIsMobile() {
  const [mobile, setMobile] = useState(read);
  useEffect(() => {
    if (typeof window.matchMedia !== "function") return undefined;
    const mq = window.matchMedia(MOBILE_QUERY);
    const onChange = () => setMobile(mq.matches);
    onChange();
    mq.addEventListener("change", onChange);
    return () => mq.removeEventListener("change", onChange);
  }, []);
  return mobile;
}
