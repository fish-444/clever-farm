import { TrashView } from "@/components/records/trash-view";
import { TopBar } from "@/components/scan/parts";

// 휴지통 (D70). Under /records so the development demo entry (D63) reaches it too.
export default function TrashPage() {
  return (
    <>
      <TopBar title="휴지통" back="/records" />
      <TrashView />
    </>
  );
}
