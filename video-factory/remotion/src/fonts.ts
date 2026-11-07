import { cancelRender, continueRender, delayRender } from "remotion";
import dmSans from "./fonts/dm-sans-latin.woff2";
import jetBrainsMono from "./fonts/jetbrains-mono-latin.woff2";

export const dmSansFontFamily = "DM Sans";
export const jetBrainsFontFamily = "JetBrains Mono";

// The same pinned variable fonts formerly fetched by @remotion/google-fonts.
// Bundling them with source keeps image-only and source-mounted renders offline.
if (typeof document !== "undefined") {
  // Pinned renderer bootstrap initializes its handle list after user imports.
  // Register after that synchronous bootstrap, or continueRender loses the
  // handles and their orphan timers cancel otherwise healthy long exports.
  queueMicrotask(() => {
    for (const [family, url] of [[dmSansFontFamily, dmSans], [jetBrainsFontFamily, jetBrainsMono]]) {
      const handle = delayRender(`Loading local ${family}`);
      const font = new FontFace(family, `url("${url}") format("woff2")`, { weight: "100 900", style: "normal" });
      font.load().then(() => {
        document.fonts.add(font);
        continueRender(handle);
      }).catch(cancelRender);
    }
  });
}
