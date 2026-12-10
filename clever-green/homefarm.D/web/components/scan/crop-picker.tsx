"use client";

import { useId, useState } from "react";
import { cn } from "@/lib/utils";
import type { ShapeScore } from "@/lib/scan/contract";
import { GROUPS, UNKNOWN_SHAPE, chooseCrop, groupInfo, shapeChoice, shapeInfo, shapesOf, suggestions, type CropChoice, type CropGroup } from "@/lib/scan/crops";
import { field } from "./sheets";
import { ShapeThumb } from "./viewer-3d";

/**
 * Two-step crop registration (D83): step 1 one of 6 groups, step 2 a name (autocomplete from the group, free text
 * allowed), then the 3D shape it gets; "모양 바꾸기" picks another shape of the same group.
 */
export function CropPicker({
  value,
  onChange,
  disabled,
  suggest,
  ask,
}: {
  value: CropChoice | null;
  onChange: (c: CropChoice) => void;
  disabled?: boolean;
  /** D110: shape suggestions of the scan (top 3, and the one applied automatically at >= 0.5). */
  suggest?: { top3: ShapeScore[]; auto: string | null };
  /** Check sheet (D121): section headings that ask the question; the edit sheet has its own heading. */
  ask?: boolean;
}) {
  const guessed = !!suggest && suggest.top3.length > 0; // no suggestions (no shape model on the server): that part is not drawn at all
  // An auto shape starts chosen (its group with it); the owner still confirms by saving.
  const start = value ?? (suggest?.auto ? shapeChoice(suggest.auto) : null);
  const [group, setGroup] = useState<CropGroup | null>(start?.group ?? null);
  const [name, setName] = useState(value?.name ?? "");
  const [shape, setShape] = useState<string | null>(start?.shape_source === "user" ? start.shape : null);
  const [shapesOpen, setShapesOpen] = useState(false);
  const listId = useId();

  const emit = (g: CropGroup, n: string, s: string | null) => onChange(chooseCrop(g, n, s));
  const current = group ? chooseCrop(group, name, shape) : null;

  const pickShape = (key: string) => {
    const c = shapeChoice(key);
    setGroup(c.group);
    setShape(c.shape);
    setShapesOpen(false);
    emit(c.group, name, c.shape);
  };

  return (
    <div className="space-y-3">
      {suggest && guessed && (
        <div role="group" aria-labelledby={`${listId}-s1`} className="space-y-2">
          <h3 id={`${listId}-s1`} className="text-base font-bold text-foreground">① 3D 모양 · 사진 추정</h3>
          <p className="text-sm text-muted-foreground">사진을 보고 추정했어요. 고르면 어울리는 무리가 같이 골라져요.</p>
          <div className="grid grid-cols-4 gap-2">
            {[...suggest.top3.map((s) => s.shape), UNKNOWN_SHAPE].filter((k, i, all) => all.indexOf(k) === i).map((key) => (
              <button
                key={key}
                type="button"
                disabled={disabled}
                aria-pressed={current?.shape === key}
                className={cn("flex min-h-11 flex-col items-center gap-1 rounded-lg border bg-card p-2 text-[13px] break-keep text-foreground", current?.shape === key && "border-primary bg-accent")}
                onClick={() => pickShape(key)}
              >
                <ShapeThumb shape={key} size={48} />
                {key === UNKNOWN_SHAPE ? "기타/모르겠음" : shapeInfo(key).label_ko}
                {key === suggest.auto && <span className="rounded bg-muted px-1 text-[13px] text-muted-foreground">사진 추정</span>}
              </button>
            ))}
          </div>
        </div>
      )}
      {ask && <h3 className="text-base font-bold text-foreground">{guessed ? "② 어떤 작물인가요? · 직접 확인" : "어떤 작물인가요?"}</h3>}
      <p id={`${listId}-g`} className="text-sm text-muted-foreground">1단계 무리</p>
      <div role="group" aria-labelledby={`${listId}-g`} className="grid grid-cols-2 gap-2">
        {GROUPS.map((g) => (
          <button
            key={g.key}
            type="button"
            disabled={disabled}
            aria-pressed={group === g.key}
            className={cn(
              "flex min-h-14 items-center gap-2 rounded-lg border bg-card px-2 text-left text-base font-medium text-foreground transition-colors",
              group === g.key && "border-primary bg-accent",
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
            {ask ? "2단계 작물 이름" : "2단계 작물 이름 · 목록에 없으면 직접 적어 주세요"}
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
