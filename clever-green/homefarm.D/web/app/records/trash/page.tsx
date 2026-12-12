import { TrashView } from "@/components/records/trash-view";
import { TopBar } from "@/components/scan/parts";
import { registrationOnly } from "@/lib/release";

// 휴지통 (D70). Under /records so the development demo entry (D63) reaches it too.
export default function TrashPage() {
  return (
    <>
      <TopBar title="휴지통" back={registrationOnly() ? "/account" : "/records"} />
      <TrashView />
    </>
  );
}
