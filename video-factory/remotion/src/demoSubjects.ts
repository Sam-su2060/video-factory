import {
  Armchair, Camera, Car, CodeXml, Coffee, Database, FileText, FolderOpen, Laptop, LockKeyhole, Mic, Printer, QrCode, Router,
  ScanSearch, Server, Signpost, Sprout, Terminal, WashingMachine, createLucideIcon, type LucideIcon,
} from "lucide-react";

// Lucide has no espresso machine: hopper, body, group head with handle, cup and drip tray.
const EspressoMachine = createLucideIcon("espresso-machine", [
  ["path", { d: "M7 5V3h10v2", key: "hopper" }],
  ["path", { d: "M4 21V7a2 2 0 0 1 2-2h12a2 2 0 0 1 2 2v3H8v11", key: "body" }],
  ["path", { d: "M3 21h18", key: "tray" }],
  ["path", { d: "M11 10v2.5h5V10M16 11.5h5", key: "group" }],
  ["path", { d: "M13.5 12.5v1.5", key: "pour" }],
  ["path", { d: "M11.5 16h4v1.5a2 2 0 0 1-4 0zM15.5 16.5h1a.75.75 0 0 1 0 1.5h-1", key: "cup" }],
  ["path", { d: "M8 7.5h.01M11 7.5h.01", key: "lights" }],
]);

// Names match SUBJECTS in app/video_factory/stages/demonstration.py.
export const demoSubjects = {
  espresso: EspressoMachine, coffee: Coffee, router: Router, furniture: Armchair, appliance: WashingMachine, vehicle: Car, plant: Sprout,
  sign: Signpost, printer: Printer, laptop: Laptop, terminal: Terminal, qr: QrCode, code: CodeXml, document: FileText,
  files: FolderOpen, database: Database, server: Server, lock: LockKeyhole, audio: Mic, camera: Camera, object: ScanSearch,
} satisfies Record<string, LucideIcon>;

export type DemoSubject = keyof typeof demoSubjects;
export type DeviceDemoData = {
  surface: "phone" | "screen"; subject: string; icon: DemoSubject; subject_frame?: number; voice_frame?: number;
};
