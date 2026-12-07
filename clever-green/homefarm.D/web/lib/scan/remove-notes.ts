// What "식물 아님" and "이번 스캔 되돌리기" do to a plant the scan created, said the same way everywhere (D70).
// Saved data: the plant goes to the trash with the owner's records of it (save_shelf_state). The demo has no
// plant trash: logic.ts removes the demo plant.
export function takenBackNote(mode: "fixture" | "backend"): string {
  return mode === "backend"
    ? "이 스캔이 만든 식물은 휴지통으로 가요. 그 식물에 남긴 기록·사진도 함께 가고, 기록 탭 아래 \"휴지통\" 에서 복원할 수 있어요."
    : "데모에서는 이 스캔이 만든 식물이 바로 지워져요 (데모에는 식물 휴지통이 없어요).";
}
