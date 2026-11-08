import { createServerClient } from "@supabase/ssr";
import { cookies } from "next/headers";
import { cloudConfigured } from "./cloudClient";

export async function serverCloudClient() {
  if (!cloudConfigured()) return null;
  const jar = await cookies();
  const client = createServerClient(process.env.NEXT_PUBLIC_SUPABASE_URL!, process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY!, {
    cookies: {
      getAll: () => jar.getAll(),
      setAll: (values) => { for (const { name, value, options } of values) jar.set(name, value, options); },
    },
  });
  return client;
}

export async function authenticatedCloud() {
  const client = await serverCloudClient();
  if (!client) return null;
  const { data, error } = await client.auth.getUser();
  return error || !data.user ? null : { client, user: data.user };
}
