import { redirect } from "next/navigation";

import { authToken } from "@/lib/api";

export default async function Home() {
  const token = await authToken();
  redirect(token ? "/runs" : "/login");
}
