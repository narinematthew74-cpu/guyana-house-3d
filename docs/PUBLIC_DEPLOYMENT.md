# Public app deployment

The chosen target is a public web app with private accounts, cloud projects and server-side floor-plan inference. The code can still run locally without a cloud account. It is not published, and live account/storage verification requires a configured Supabase project.

## What is implemented

- Supabase email/password sign-in, signup, email confirmation callback, password reset and sign-out in Settings.
- A cloud ProjectRepository behind the existing editor interface. Account-specific browser backups are written before network saves.
- Canonical project validation on the server, source-image transfer across browsers, authenticated owner filtering and database row-level security.
- Revision checks for atomic saves/deletes. Conflicts preserve the local backup and require reopening after exporting unsynced edits.
- Account-required hosted AI imports, one inference process at a time and ten imports per user per hour per serving process.
- A pinned, hash-checked inference checkpoint. Training candidates never change the selection.
- A standalone Next.js build and Docker image containing the Python inference runtime. Caddy handles HTTPS and request body size limits.

## External setup required

1. Create a Supabase project and apply [deploy/supabase.sql](../deploy/supabase.sql) and [deploy/feedback.sql](../deploy/feedback.sql) in its SQL editor. Email confirmation must be enabled. Set a minimum password length of 12 and configure production email delivery. Enable signup rate limits/CAPTCHA appropriate to the audience.
2. Set the Auth site URL to the public HTTPS origin, and allow the `/auth/callback` URL including its recovery query. The browser that requests an email link must retain its PKCE verifier until the callback completes.
3. Copy `deploy/.env.example` to `deploy/.env`; enter the Supabase URL, **publishable** key and domain. Never use a service-role key. The public values are required at image build time and at runtime.
4. Provision a Docker-capable Linux host with at least 3 GB available memory for this app; point the domain's DNS to it. This has not been purchased or provisioned. The Sites Worker runtime cannot run this app's Python/PyTorch subprocess, so deploying the full app requires a compatible host or an external inference service.
5. From the repository root, package the verified selected checkpoint:

   ```powershell
   & backend/.venv/Scripts/python.exe ai/tools/package_serving_model.py
   ```

6. On the host, run:

   ```sh
   docker compose --env-file deploy/.env -f deploy/compose.yaml up --build -d
   ```

7. Verify signup/confirmation/reset, two separate accounts, project isolation, cloud save/reload across two browsers, source-image restoration, edit conflicts, AI import and HTTPS. No live Supabase test or container build has been performed yet. Back up the Supabase database and configure uptime/error monitoring before wider release.

## Local account development

Copy `frontend/.env.example` to `.env.local` and fill the Supabase values. `APP_ORIGIN` must match the exact browser origin. Restart the frontend after changing environment variables. Blank cloud settings keep local storage active; account switching keeps local and each account's backups separate. Existing local projects are not automatically uploaded; export and import them into the signed-in workspace.

Review drawings are private per account and stored alongside the project in a separate assets field. The request cap is 16 MB including project and images; the canonical project cap remains 5 MB. Account-owned backup exports contain project JSON, not bundled source images.

The SQL migration intentionally retains data under row-level security rather than using privileged server credentials. API tests inspect owner and revision conditions; they do not substitute for executing the policies against a real database. Quotas and inference concurrency currently apply to one serving process, not a distributed deployment.

## AI release status

Model packaging preserves dataset provenance and existing release flags. It does not approve unresolved release flags, demonstrate Guyanese accuracy, or turn synthetic evaluations into real-plan evidence. Check `run.json`, validation reports and real-plan evaluations before selecting a checkpoint. Keep the old checkpoint available for rollback.

Primary implementation references: [Supabase SSR](https://supabase.com/docs/guides/auth/server-side/creating-a-client?queryGroups=framework&framework=nextjs), [row-level security](https://supabase.com/docs/guides/database/postgres/row-level-security), and the installed Next.js route/proxy documentation.
