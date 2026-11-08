import { serverCloudClient } from "@/lib/cloudServer";

export async function GET(request: Request) {
  const url = new URL(request.url);
  const client = await serverCloudClient();
  const code = url.searchParams.get("code");
  if (!client || !code) return new Response("This sign-in link is invalid. Request a new link from Settings.", { status: 400 });
  const { error } = await client.auth.exchangeCodeForSession(code);
  if (error) return new Response("This sign-in link has expired. Request a new link from Settings.", { status: 400 });
  const destination = new URL(url.searchParams.get("recovery") === "1" ? "/?recovery=1#settings" : "/#settings", process.env.APP_ORIGIN || url.origin);
  return Response.redirect(destination, 303);
}
