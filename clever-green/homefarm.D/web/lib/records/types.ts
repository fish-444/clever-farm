// Records of the 기록 tab. One RecordItem is what the owner sees as one record, also when it covers several
// plants: in the database that is one row per plant with a shared group_id (decision D66).
import type { MeasureView } from "./measure";
import { FlaskConicalIcon, CameraIcon, DropletIcon, MessageSquareIcon, ScanLineIcon, ShovelIcon, type LucideIcon } from "lucide-react";

export type RecordKind = "water" | "fertilizer" | "repot" | "care" | "comment" | "photo" | "scan" | "analysis";
/** Kinds the owner writes. "scan" and "analysis" rows are made by the app and are read-only here. */
export const WRITE_KINDS = ["water", "fertilizer", "repot", "care", "comment", "photo"] as const;
export type WriteKind = (typeof WRITE_KINDS)[number];

export const KIND_LABEL: Record<RecordKind, string> = {
  water: "물주기",
  fertilizer: "비료",
  repot: "분갈이",
  care: "기타 관리",
  comment: "코멘트",
  photo: "사진",
  scan: "스캔",
  analysis: "분석",
};

/** The six marks of the calendar. Several kinds can share one mark. */
export type Mark = "water" | "fertilizer" | "care" | "photo" | "comment" | "auto";
export const MARKS: { id: Mark; label: string; icon: LucideIcon }[] = [
  { id: "water", label: "물주기", icon: DropletIcon },
  { id: "fertilizer", label: "비료", icon: FlaskConicalIcon },
  { id: "care", label: "분갈이·기타 관리", icon: ShovelIcon },
  { id: "photo", label: "사진", icon: CameraIcon },
  { id: "comment", label: "코멘트", icon: MessageSquareIcon },
  { id: "auto", label: "스캔·분석", icon: ScanLineIcon },
];
export const MARK_OF: Record<RecordKind, Mark> = {
  water: "water",
  fertilizer: "fertilizer",
  repot: "care",
  care: "care",
  comment: "comment",
  photo: "photo",
  scan: "auto",
  analysis: "auto",
};

export interface RecordItem {
  /** Group id (the id of the only row for a record written before groups existed). */
  id: string;
  kind: RecordKind;
  greenhouse_id: string;
  /** Empty = the whole greenhouse. */
  plant_ids: string[];
  /** YYYY-MM-DD on the owner's device. */
  date: string;
  /** HH:MM, optional. */
  time: string | null;
  memo: string;
  /** 비료 only. */
  amount: number | null;
  unit: string | null;
  /** Stored photo: a path in the private bucket, or a data: URL in the demo. */
  photo: string | null;
  created_at: string;
  readonly: boolean;
  /** Where a read-only row leads (a scan), if anywhere. */
  href?: string;
  /** Backend only: plant id ("" = whole greenhouse) -> database row id. */
  rows?: Record<string, string>;
  /** 분석 only: the measured values to show (homefarm.C per-plant measurement, D79). */
  measure?: MeasureView;
  /** Set while the record is in the trash (휴지통, D70). */
  deleted_at?: string | null;
}

/** One line of the trash: a record, or a plant a scan made that was taken back (with the records that went with it). */
export type TrashEntry =
  | { kind: "record"; record: RecordItem; deleted_at: string }
  | { kind: "plant"; id: string; name: string; greenhouse_id: string | null; deleted_at: string; records: number };

/** What the "+ 기록" sheet sends. */
export interface RecordInput {
  kind: WriteKind;
  greenhouse_id: string;
  plant_ids: string[];
  date: string;
  time: string | null;
  memo: string;
  amount: number | null;
  unit: string | null;
  /** New photo file (kind "photo", new records only). */
  file?: Blob | null;
}

export interface Scope {
  /** null = every greenhouse of the owner ("전체 기록"). */
  greenhouseId: string | null;
}

export interface PlantCare {
  soil: string | null;
  water_interval_days: number | null;
}

/** Longest memo, the same limit as the day_comments.text check in the database. */
export const MEMO_MAX = 2000;
/** Records per load of the 목록 (timeline) view. */
export const TIMELINE_PAGE = 30;
