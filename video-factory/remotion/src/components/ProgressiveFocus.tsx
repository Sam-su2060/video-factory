import React from "react";

export const ProgressiveFocus: React.FC<{ active: boolean; children: React.ReactNode; accent: string }> = ({ active, children, accent }) =>
  <div data-progressive-focus={active ? "active" : "context"} style={{ opacity: active ? 1 : .66,
    borderLeft: `4px solid ${active ? accent : "transparent"}`, background: active ? `${accent}18` : "transparent" }}>{children}</div>;
