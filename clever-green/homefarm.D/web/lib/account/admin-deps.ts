import { createClient, type SupabaseClient } from "@supabase/supabase-js";
import { SUPABASE_URL } from "@/lib/supabase/env";
import type { DeleteAccountDeps } from "./delete-account";
import { listAll, PHOTO_BUCKET as BUCKET } from "./storage-list";

// Server-only secrets, read from the server environment. Never put them in a file or expose them to the browser.
//   SUPABASE_SECRET_KEY : Supabase secret key (sb_secret_...) of the same project
//   KAKAO_ADMIN_KEY     : Kakao "서비스 앱 어드민 키" of the app used for login
export function deletionConfigured(): boolean {
  return Boolean(process.env.SUPABASE_SECRET_KEY && process.env.KAKAO_ADMIN_KEY && SUPABASE_URL);
}

const KAKAO_PROVIDER = "custom:kakao";
const KAKAO_UNLINK_URL = "https://kapi.kakao.com/v1/user/unlink";

function adminClient(): SupabaseClient {
  return createClient(SUPABASE_URL, process.env.SUPABASE_SECRET_KEY ?? "", {
    auth: { persistSession: false, autoRefreshToken: false },
  });
}

export function adminDeleteDeps(): DeleteAccountDeps {
  const admin = adminClient();
  return {
    async getKakaoId(userId) {
      const { data, error } = await admin.auth.admin.getUserById(userId);
      if (error || !data.user) throw new Error("user lookup failed");
      const identity = (data.user.identities ?? []).find((i) => i.provider === KAKAO_PROVIDER);
      if (!identity) return null;
      // For OAuth identities `id` is the provider's account id: the Kakao member number.
      if (!/^\d+$/.test(identity.id)) throw new Error("unexpected Kakao id format");
      return identity.id;
    },
    async listPhotoPaths(userId) {
      const { data, error } = await admin.from("photos").select("storage_path").eq("user_id", userId);
      if (error) throw new Error("photo list failed");
      return data.map((row) => row.storage_path as string);
    },
    listStoredPaths(userId) {
      return listAll(admin, userId);
    },
    async unlinkKakao(kakaoId) {
      const response = await fetch(KAKAO_UNLINK_URL, {
        method: "POST",
        headers: {
          Authorization: `KakaoAK ${process.env.KAKAO_ADMIN_KEY ?? ""}`,
          "Content-Type": "application/x-www-form-urlencoded;charset=utf-8",
        },
        body: new URLSearchParams({ target_id_type: "user_id", target_id: kakaoId }),
      });
      if (!response.ok) throw new Error("kakao unlink failed");
    },
    async removeFiles(paths) {
      const { error } = await admin.storage.from(BUCKET).remove(paths);
      if (error) throw new Error("storage remove failed");
    },
    async deleteUser(userId) {
      const { error } = await admin.auth.admin.deleteUser(userId);
      if (error) throw new Error("user delete failed");
    },
  };
}
