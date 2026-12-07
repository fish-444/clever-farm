// Crop list (D20: from a config file, not code) and the contract crop_type -> crop id mapping, in one place.
import config from "./crops.json";
import type { ContractCrop } from "./contract";

export interface Crop {
  id: string;
  label: string;
  short: string;
}

export const CROPS: Crop[] = [...config.crops].sort((a, b) => a.order - b.order);

/** Contract crop_type -> crop config id. null ("other") means the owner must pick: shown as "종류 확인 필요". */
export function cropFromContract(t: ContractCrop): string | null {
  return (config.contract_crop_map as Record<string, string | null>)[t] ?? null;
}

export function cropLabel(id: string | null): string {
  return CROPS.find((c) => c.id === id)?.label ?? "종류 확인 필요";
}

export function cropShort(id: string | null): string {
  return CROPS.find((c) => c.id === id)?.short ?? "식물";
}

/** How long "이번 스캔 되돌리기" stays (D61, value is a proposal): until the next scan or this many hours. */
export const UNDO_WINDOW_HOURS = 24;
