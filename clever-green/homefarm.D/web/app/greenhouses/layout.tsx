import { DemoBanner, DevReset } from "@/components/scan/demo-banner";

export default function GreenhousesLayout({ children }: LayoutProps<"/greenhouses">) {
  return (
    <div className="mx-auto flex w-full max-w-md flex-1 flex-col pb-[max(1rem,env(safe-area-inset-bottom))]">
      <DemoBanner />
      {children}
      <DevReset />
    </div>
  );
}
