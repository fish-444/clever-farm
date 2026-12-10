import { notFound } from "next/navigation";
import { TopBar } from "@/components/scan/parts";
import { registrationOnly } from "@/lib/release";
import { RecordsView } from "@/components/records/records-view";

// "전체 기록" (S1-3): the 기록 tab of every greenhouse in one place. Same component, no greenhouse filter.
export default function AllRecordsPage() {
  if (registrationOnly()) notFound(); // D110: records are not in the registration release
  return (
    <>
      <TopBar title="전체 기록" back="/greenhouses" />
      <div className="p-4">
        <RecordsView greenhouseId={null} />
      </div>
    </>
  );
}
