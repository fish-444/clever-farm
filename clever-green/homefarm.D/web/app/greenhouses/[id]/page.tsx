import { GreenhouseView } from "@/components/scan/greenhouse-view";

export default async function GreenhousePage({ params, searchParams }: PageProps<"/greenhouses/[id]">) {
  const { id } = await params;
  const { tab, plant } = await searchParams;
  return <GreenhouseView greenhouseId={id} tab={typeof tab === "string" ? tab : "plants"} plantId={typeof plant === "string" ? plant : undefined} />;
}
