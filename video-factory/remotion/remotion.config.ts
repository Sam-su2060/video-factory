import { Config } from "@remotion/cli/config";

// Remotion configuration for YouTube Studio project
// TODO: Customize configuration as needed

Config.setVideoImageFormat("jpeg");
Config.setOverwriteOutput(true);

// Optional: Set default render settings
// Config.setPixelFormat("yuv420p");
// Config.setCodec("h264");

console.log("Remotion config loaded for YouTube Studio project");
