import type { Metadata, Viewport } from "next";
import { Noto_Sans_KR } from "next/font/google";
import "./globals.css";
import { APP_NAME } from "@/lib/app-config";

// Korean screens need a family drawn for Hangul; without it each device falls back to its own system font.
const notoSansKr = Noto_Sans_KR({ weight: ["400", "500", "700"], display: "swap", preload: false, variable: "--font-noto-kr" });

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
    <html lang="ko" className={`${notoSansKr.variable} h-full antialiased`}>
      <body className="min-h-full flex flex-col">{children}</body>
    </html>
  );
}
