import { redirect } from "next/navigation";
import { createClient } from "@/lib/supabase/server";

// B3 (D90): the first screen is the shelf. One greenhouse opens it directly; otherwise the greenhouse list.
export default async function Home() {
  const supabase = await createClient();
  const { data: rows } = await supabase.from("workbenches").select("id").limit(2);
  redirect(rows?.length === 1 ? `/greenhouses/${rows[0].id}` : "/greenhouses");
}
