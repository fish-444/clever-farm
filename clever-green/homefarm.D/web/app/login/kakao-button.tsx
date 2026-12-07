"use client";

import { useState } from "react";
import { createClient } from "@/lib/supabase/client";

// Development button: Kakao yellow, 12px radius, label "카카오 로그인".
// Before release it must be replaced with the official Kakao button resource (the symbol is mandatory).
// Supabase's built-in "kakao" provider always asks Kakao for account_email and profile_image, which this
// app does not request (decision D43), so Kakao answers KOE205. A custom OIDC provider with the scopes
// "openid, profile_nickname" is used instead (Supabase dashboard > Authentication > Custom Providers).
const KAKAO_PROVIDER = "custom:kakao";

export function KakaoButton() {
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);

  async function signIn() {
    setBusy(true);
    setFailed(false);
    const supabase = createClient();
    const { error } = await supabase.auth.signInWithOAuth({
      provider: KAKAO_PROVIDER,
      options: { redirectTo: `${window.location.origin}/auth/callback` },
    });
    if (error) {
      setBusy(false);
      setFailed(true);
    }
  }

  return (
    <div className="flex flex-col gap-2">
      <button
        type="button"
        onClick={signIn}
        disabled={busy}
        className="h-12 w-full rounded-[12px] bg-[#FEE500] text-base font-medium text-black/85 disabled:opacity-60"
      >
        {busy ? "카카오로 이동 중…" : "카카오 로그인"}
      </button>
      {failed && <p className="text-sm text-destructive">로그인을 시작하지 못했어요. 잠시 뒤 다시 시도해 주세요.</p>}
    </div>
  );
}
