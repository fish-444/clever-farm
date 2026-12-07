import type { Metadata, Viewport } from "next";
import "./globals.css";
import { APP_NAME } from "@/lib/app-config";

export const metadata: Metadata = {
  title: APP_NAME,
  description: "식물 사진과 관리 기록으로 상태를 살피고 돌봄을 돕는 서비스",
};

// viewport-fit=cover lets the layout use env(safe-area-inset-*) on phones with a notch.
export const viewport: Viewport = {
  viewportFit: "cover",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="ko" className="h-full antialiased">
      <body className="min-h-full flex flex-col">{children}</body>
    </html>
  );
}
