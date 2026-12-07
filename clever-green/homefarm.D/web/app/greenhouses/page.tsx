import Link from "next/link";
import { DemoGreenhouseLinks, GreenhouseCreate } from "@/components/scan/demo-banner";

export default function GreenhousesPage() {
  return (
    <main className="space-y-3 p-4">
      <h1 className="text-xl font-bold">온실</h1>
      <DemoGreenhouseLinks />
      <Link href="/records" className="flex min-h-12 items-center justify-center rounded-xl border bg-card font-semibold">
        전체 기록 보기
      </Link>
      <GreenhouseCreate />
    </main>
  );
}
