import {
  Armchair, Camera, Car, CodeXml, Coffee, Database, FileText, FolderOpen, Laptop, LockKeyhole, Mic, Printer, Router,
  ScanSearch, Server, Signpost, Sprout, Terminal, WashingMachine, type LucideIcon,
} from "lucide-react";

// Names match SUBJECTS in app/video_factory/stages/demonstration.py.
export const demoSubjects = {
  coffee: Coffee, router: Router, furniture: Armchair, appliance: WashingMachine, vehicle: Car, plant: Sprout,
  sign: Signpost, printer: Printer, laptop: Laptop, terminal: Terminal, code: CodeXml, document: FileText,
  files: FolderOpen, database: Database, server: Server, lock: LockKeyhole, audio: Mic, camera: Camera, object: ScanSearch,
} satisfies Record<string, LucideIcon>;

export type DemoSubject = keyof typeof demoSubjects;
export type DeviceDemoData = {
  surface: "phone" | "screen"; subject: string; icon: DemoSubject; subject_frame?: number; voice_frame?: number;
};
