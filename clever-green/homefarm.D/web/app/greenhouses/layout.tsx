import { DemoBanner, DevReset } from "@/components/scan/demo-banner";

export default function GreenhousesLayout({ children }: LayoutProps<"/greenhouses">) {
  return (
    // a page marked data-wide (greenhouse 식물 tab, D88) uses the PC width; everything else stays a phone column
    <div className="mx-auto flex w-full max-w-md flex-1 flex-col pb-[max(1rem,env(safe-area-inset-bottom))] lg:has-[[data-wide]]:max-w-6xl">
      <DemoBanner />
      {children}
      <DevReset />
    </div>
  );
}
