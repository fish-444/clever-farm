import { ScanResult } from "@/components/scan/scan-result";

export default async function ScanResultPage({ params }: PageProps<"/greenhouses/[id]/scan/[scanId]">) {
  const { id, scanId } = await params;
  return <ScanResult greenhouseId={id} scanId={scanId} />;
}
