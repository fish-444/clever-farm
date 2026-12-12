import { Gone } from "@/components/scan/parts";

// An unknown address, or a screen the registration release does not have (D110).
export default function NotFound() {
  return <Gone title="찾을 수 없어요" text="이 주소의 화면은 없어요." back="/" />;
}
