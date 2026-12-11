import type { PropsWithChildren } from "react";

export function PageTransition({ children }: PropsWithChildren) {
  // A page-wide opacity/transform animation is unsafe in Safari when a tab
  // is restored from bfcache: WebKit may retain the transparent compositor
  // layer even though React has rendered the data.  Keep pages unanimated;
  // component-level feedback remains available where it is non-critical.
  return <div>{children}</div>;
}
