// Account deletion (decision D48): delete everything immediately.
// Order (plan section 4-7): read what is needed -> unlink Kakao -> delete Storage files -> delete the user
// (table rows go with the user through ON DELETE CASCADE). Kakao is unlinked first so that a failure in a
// later step can be retried: the user signs in again and repeats the deletion.
// This file has no imports so it can be tested with `node --test` directly.

export type DeleteStep = "read" | "unlink_kakao" | "delete_files" | "delete_user";

export type DeleteResult = { ok: true; filesRemoved: number; kakaoUnlinked: boolean } | { ok: false; step: DeleteStep };

export interface DeleteAccountDeps {
  /** Kakao member number of this user, or null when the account has no Kakao identity. */
  getKakaoId(userId: string): Promise<string | null>;
  /** Storage paths recorded in the photos table for this user. */
  listPhotoPaths(userId: string): Promise<string[]>;
  /** Every object actually stored under "<userId>/" (catches files without a table row). */
  listStoredPaths(userId: string): Promise<string[]>;
  unlinkKakao(kakaoId: string): Promise<void>;
  /** Removes at most REMOVE_BATCH paths per call. */
  removeFiles(paths: string[]): Promise<void>;
  deleteUser(userId: string): Promise<void>;
}

// Supabase Storage removes at most 1000 objects per call.
export const REMOVE_BATCH = 1000;

export async function deleteAccount(deps: DeleteAccountDeps, userId: string): Promise<DeleteResult> {
  let kakaoId: string | null;
  let paths: string[];
  try {
    kakaoId = await deps.getKakaoId(userId);
    const recorded = await deps.listPhotoPaths(userId);
    const stored = await deps.listStoredPaths(userId);
    // Only this user's folder is ever touched, whatever the table says.
    paths = [...new Set([...recorded, ...stored])].filter((p) => p.startsWith(`${userId}/`));
  } catch {
    return { ok: false, step: "read" };
  }

  if (kakaoId !== null) {
    try {
      await deps.unlinkKakao(kakaoId);
    } catch {
      return { ok: false, step: "unlink_kakao" };
    }
  }

  try {
    for (let i = 0; i < paths.length; i += REMOVE_BATCH) {
      await deps.removeFiles(paths.slice(i, i + REMOVE_BATCH));
    }
  } catch {
    return { ok: false, step: "delete_files" };
  }

  try {
    await deps.deleteUser(userId);
  } catch {
    return { ok: false, step: "delete_user" };
  }
  return { ok: true, filesRemoved: paths.length, kakaoUnlinked: kakaoId !== null };
}
