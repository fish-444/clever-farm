import type { SupabaseClient } from "@supabase/supabase-js";

export const PHOTO_BUCKET = "photos";
const LIST_PAGE = 1000;

// Lists every object under a folder, going into sub-folders (folder entries have no id).
// Used with the admin client for account deletion and with the user's own session for the export.
export async function listAll(client: SupabaseClient, prefix: string): Promise<string[]> {
  const found: string[] = [];
  for (let offset = 0; ; offset += LIST_PAGE) {
    const { data, error } = await client.storage.from(PHOTO_BUCKET).list(prefix, { limit: LIST_PAGE, offset });
    if (error) throw new Error("storage list failed");
    for (const entry of data) {
      const path = `${prefix}/${entry.name}`;
      if (entry.id === null) {
        found.push(...(await listAll(client, path)));
      } else {
        found.push(path);
      }
    }
    if (data.length < LIST_PAGE) break;
  }
  return found;
}
