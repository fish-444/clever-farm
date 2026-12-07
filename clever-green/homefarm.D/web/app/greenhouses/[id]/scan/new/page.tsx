import { ScanNew } from "@/components/scan/scan-new";

export default async function ScanNewPage({ params, searchParams }: PageProps<"/greenhouses/[id]/scan/new">) {
  const { id } = await params;
  const { demo } = await searchParams;
  // ?demo=fail shows the "server not reachable" state once (development only).
  const fail = process.env.NODE_ENV === "development" && demo === "fail";
  return <ScanNew greenhouseId={id} simulateFailure={fail} />;
}
