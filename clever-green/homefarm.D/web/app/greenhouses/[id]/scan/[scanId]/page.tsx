import { ScanResult } from "@/components/scan/scan-result";

export default async function ScanResultPage({ params, searchParams }: PageProps<"/greenhouses/[id]/scan/[scanId]">) {
  const { id, scanId } = await params;
  const { kept } = await searchParams; // scan-new: old plants "전부 다시 등록" could not archive
  return <ScanResult greenhouseId={id} scanId={scanId} kept={Number(kept) || 0} />;
}
