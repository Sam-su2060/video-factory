import React from "react";
import { registerRoot, Still } from "remotion";
import { ThumbnailStill } from "./compositions/ThumbnailStill";

// Dedicated entry: no video props, remote assets, screenshots or video frame.
registerRoot(() => <Still id="ThumbnailStill" component={ThumbnailStill} width={1280} height={720}
  defaultProps={{ title: "Offline thumbnail", subtitle: "Preparation only" }} />);
