"use client";

import { useId, useState } from "react";
import { cn } from "@/lib/utils";
import { GROUPS, chooseCrop, groupInfo, shapeInfo, shapesOf, suggestions, type CropChoice, type CropGroup } from "@/lib/scan/crops";
import { field } from "./sheets";
import { ShapeThumb } from "./viewer-3d";

/**
 * Two-step crop registration (D83): step 1 one of 6 groups, step 2 a name (autocomplete from the group, free text
 * allowed), then the 3D shape it gets; "모양 바꾸기" picks another shape of the same group.
 */
export function CropPicker({ value, onChange, disabled }: { value: CropChoice | null; onChange: (c: CropChoice) => void; disabled?: boolean }) {
  const [group, setGroup] = useState<CropGroup | null>(value?.group ?? null);
  const [name, setName] = useState(value?.name ?? "");
  const [shape, setShape] = useState<string | null>(value?.shape_source === "user" ? value.shape : null);
  const [shapesOpen, setShapesOpen] = useState(false);
  const listId = useId();

  const emit = (g: CropGroup, n: string, s: string | null) => onChange(chooseCrop(g, n, s));
  const current = group ? chooseCrop(group, name, shape) : null;

  return (
    <div className="space-y-3">
      <div role="group" aria-label="1단계 · 무리" className="grid grid-cols-2 gap-2">
        {GROUPS.map((g) => (
          <button
            key={g.key}
            type="button"
            disabled={disabled}
            aria-pressed={group === g.key}
            className={cn(
              "flex min-h-14 items-center gap-2 rounded-lg border bg-card px-2 text-left text-base font-medium transition-colors",
              group === g.key && "border-foreground/40 bg-accent",
            )}
            onClick={() => {
              setGroup(g.key);
              setShape(null); // a new group resets the shape to its mapping or default
              setShapesOpen(false);
              emit(g.key, name, null);
            }}
          >
            <span aria-hidden className="size-3 shrink-0 rounded-full ring-1 ring-foreground/50" style={{ background: g.color }} />
            <ShapeThumb shape={g.default_shape} size={32} />
            <span className="min-w-0">{g.label_ko}</span>
          </button>
        ))}
      </div>

      {group && current && (
        <>
          <label className="block text-sm text-muted-foreground">
            2단계 · 이름 (목록에 없으면 그대로 적어 주세요)
            <input
              className={field}
              list={listId}
              value={name}
              disabled={disabled}
              placeholder={`예: ${suggestions(group, "")[0] ?? "이름"}`}
              onChange={(e) => {
                setName(e.target.value);
                emit(group, e.target.value, shape);
              }}
            />
            <datalist id={listId}>
              {suggestions(group, "").map((s) => (
                <option key={s} value={s} />
              ))}
            </datalist>
          </label>

          <div className="flex items-center gap-3 rounded-lg border bg-card p-2">
            <ShapeThumb shape={current.shape} size={72} />
            <div className="min-w-0 flex-1 text-sm">
              <p className="font-medium">3D 모양 · {shapeInfo(current.shape).label_ko}</p>
              <p className="text-muted-foreground">{current.shape_source === "user" ? "직접 고른 모양" : current.name_source === "list" ? "이름에 맞춘 모양" : `${groupInfo(group).label_ko} 기본 모양`}</p>
            </div>
            <button
              type="button"
              disabled={disabled}
              aria-expanded={shapesOpen}
              className="min-h-11 shrink-0 rounded-lg border px-3 text-sm font-medium"
              onClick={() => setShapesOpen(!shapesOpen)}
            >
              모양 바꾸기
            </button>
          </div>

          {shapesOpen && (
            <div role="group" aria-label="같은 무리의 모양" className="grid grid-cols-3 gap-2">
              {shapesOf(group).map((s) => (
                <button
                  key={s.shape_key}
                  type="button"
                  disabled={disabled}
                  aria-pressed={current.shape === s.shape_key}
                  className={cn("flex flex-col items-center gap-1 rounded-lg border bg-card p-2 text-[13px]", current.shape === s.shape_key && "border-foreground/40 bg-accent")}
                  onClick={() => {
                    setShape(s.shape_key);
                    emit(group, name, s.shape_key);
                  }}
                >
                  <ShapeThumb shape={s.shape_key} size={48} />
                  {s.label_ko}
                </button>
              ))}
              {shape && (
                <button
                  type="button"
                  disabled={disabled}
                  className="rounded-lg border bg-card p-2 text-[13px]"
                  onClick={() => {
                    setShape(null);
                    emit(group, name, null);
                  }}
                >
                  이름에 맞추기
                </button>
              )}
            </div>
          )}
        </>
      )}
    </div>
  );
}

/** Same choice? (to save only what changed) */
export const sameCrop = (a: CropChoice | null, b: CropChoice | null) => JSON.stringify(a) === JSON.stringify(b);
