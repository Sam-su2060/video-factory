import { cancelRender, continueRender, delayRender } from "remotion";
import dmSans from "./fonts/dm-sans-latin.woff2";
import jetBrainsMono from "./fonts/jetbrains-mono-latin.woff2";
import instrumentSerifRegular from "./fonts/instrument-serif-regular-latin.woff2";
import instrumentSerifItalic from "./fonts/instrument-serif-italic-latin.woff2";

export const dmSansFontFamily = "DM Sans";
export const jetBrainsFontFamily = "JetBrains Mono";
export const editorialSerifFontFamily = "Instrument Serif";

const LOCAL_FONT_FACES: ReadonlyArray<[string, string, FontFaceDescriptors]> = [
  [dmSansFontFamily, dmSans, { weight: "100 900", style: "normal" }],
  [jetBrainsFontFamily, jetBrainsMono, { weight: "100 900", style: "normal" }],
  [editorialSerifFontFamily, instrumentSerifRegular, { weight: "400", style: "normal" }],
  [editorialSerifFontFamily, instrumentSerifItalic, { weight: "400", style: "italic" }],
];

// The same pinned variable/editorial fonts formerly fetched by @remotion/google-fonts.
// Bundling them with source keeps image-only and source-mounted renders offline.
if (typeof document !== "undefined") {
  // Pinned renderer bootstrap initializes its handle list after user imports.
  // Register after that synchronous bootstrap, or continueRender loses the
  // handles and their orphan timers cancel otherwise healthy long exports.
  queueMicrotask(() => {
    for (const [family, url, descriptors] of LOCAL_FONT_FACES) {
      const handle = delayRender(`Loading local ${family}`);
      const font = new FontFace(family, `url("${url}") format("woff2")`, descriptors);
      font.load().then(() => {
        document.fonts.add(font);
        continueRender(handle);
      }).catch(cancelRender);
    }
  });
}
