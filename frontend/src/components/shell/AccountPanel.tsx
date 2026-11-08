"use client";

import { useEffect, useState, type FormEvent } from "react";
import { cloudClient, cloudConfigured } from "@/lib/cloudClient";
import type { AppServices } from "./AppShell";
import { CloudProjectRepository } from "@/lib/cloudProjectRepository";
import { createProjectDocument, serializeProjectDocument, exportFileName } from "@/lib/projectDocument";
import type { ProjectSummary } from "@/lib/projectRepository";
import styles from "./Shell.module.css";

export function AccountPanel({ services }: { services: AppServices }) {
  const [mode, setMode] = useState<"signin" | "signup" | "reset" | "password">(() => typeof window !== "undefined" && new URLSearchParams(window.location.search).get("recovery") === "1" ? "password" : "signin");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [backups, setBackups] = useState<ProjectSummary[]>([]);
  useEffect(() => {
    let active = true;
    if (services.repo instanceof CloudProjectRepository) void services.repo.backup.list().then((items) => { if (active) setBackups(items); });
    return () => { active = false; };
  }, [services]);
  const act = async (event: FormEvent) => {
    event.preventDefault(); setBusy(true); setMessage("");
    try {
      const client = cloudClient();
      const result = mode === "signup" ? await client.auth.signUp({ email, password, options: { emailRedirectTo: `${window.location.origin}/auth/callback` } })
        : mode === "reset" ? await client.auth.resetPasswordForEmail(email, { redirectTo: `${window.location.origin}/auth/callback?recovery=1` })
        : mode === "password" ? await client.auth.updateUser({ password })
        : await client.auth.signInWithPassword({ email, password });
      if (result.error) throw result.error;
      setPassword("");
      setMessage(mode === "signup" ? "Check your email to confirm your account." : mode === "reset" ? "If an account exists, a password reset link has been sent." : mode === "password" ? "Password updated." : "Signed in. Projects now save to your account.");
    } catch (error) { setMessage(error instanceof Error ? error.message : "Account request failed."); }
    finally { setBusy(false); }
  };
  const exportBackup = async (id: string) => {
    try {
      if (!(services.repo instanceof CloudProjectRepository)) return;
        const { project } = await services.repo.backup.load(id);
        const url = URL.createObjectURL(new Blob([serializeProjectDocument(createProjectDocument(project))], { type: "application/json" }));
        const anchor = document.createElement("a"); anchor.href = url; anchor.download = exportFileName(project.name); anchor.click();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch { setMessage("Could not export browser backups."); }
  };
  if (!cloudConfigured()) return <div className={styles.card}><h3>Account setup pending</h3><p className={styles.muted}>Cloud accounts are not connected on this installation. You can use the editor and save projects in this browser.</p></div>;
  return <div className={styles.card}>
    {services.account && mode !== "password" ? <>
      <h3>{services.account.email}</h3><p className={styles.muted}>Projects and source drawings save privately to your account. Browser backups keep edits safe if a cloud save fails.</p>
      <div className={styles.actions}>
        <button className={styles.button} disabled={busy} onClick={() => { setBusy(true); void cloudClient().auth.signOut().then(({ error }) => { if (error) setMessage(error.message); }).finally(() => setBusy(false)); }}>Sign out</button>
        <button className={styles.button} onClick={() => setMode("password")}>Change password</button>
      </div>
      {backups.length > 0 && <><h4>Browser backups</h4><p className={styles.muted}>Download a backup before replacing unsynced edits with the cloud version.</p>
        {backups.map((item) => <div key={item.id} className={styles.actions} style={{ marginBottom: 8 }}><span>{item.name}</span>
          <button className={styles.button} onClick={() => void exportBackup(item.id)}>Download backup</button>
          <button className={styles.button} onClick={() => {
            if (!window.confirm(`Discard unsynced edits to “${item.name}” and open the cloud version next time? Download the backup first to keep your edits.`)) return;
            if (services.repo instanceof CloudProjectRepository) void services.repo.discardUnsyncedEdits(item.id).then(() => setMessage("The cloud version will open next time. Your browser backup remains until then."));
          }}>Use cloud version</button>
        </div>)}
      </>}
    </> : <form onSubmit={(event) => void act(event)}>
      <h3>{mode === "signup" ? "Create your account" : mode === "reset" ? "Reset your password" : mode === "password" ? "Set a new password" : "Sign in"}</h3>
      {mode !== "password" && <label className={styles.field}>Email<input type="email" autoComplete="email" required value={email} onChange={(event) => setEmail(event.target.value)} /></label>}
      {mode !== "reset" && <label className={styles.field}>Password<input type="password" minLength={12} required autoComplete={mode === "signin" ? "current-password" : "new-password"} value={password} onChange={(event) => setPassword(event.target.value)} /></label>}
      <div className={styles.actions}>
        <button className={styles.primary} disabled={busy} type="submit">{busy ? "Please wait…" : mode === "signup" ? "Create account" : mode === "reset" ? "Send reset link" : mode === "password" ? "Save password" : "Sign in"}</button>
        <button className={styles.button} type="button" onClick={() => setMode(mode === "signin" ? "signup" : "signin")}>{mode === "signin" ? "Create account" : "Back to sign in"}</button>
        {mode === "signin" && <button className={styles.button} type="button" onClick={() => setMode("reset")}>Forgot password?</button>}
      </div>
    </form>}
    {message && <p role="status">{message}</p>}
  </div>;
}
