'use client';
import { useEffect, useState, type ReactNode } from 'react';
import { flushDesktop, initializeDesktop } from '@/lib/desktopClient';

/** Never mount a disk-backed editor until its preferences have been loaded successfully. */
export function DesktopBootstrap({ children }: { children: ReactNode }) {
  const [ready, setReady] = useState(false);
  const [error, setError] = useState('');
  const [closing, setClosing] = useState(false);
  useEffect(() => {
    let active = true;
    void initializeDesktop().then(() => { if (active) setReady(true); }, e => { if (active) setError(String(e)); });
    const close = async () => {
      setClosing(true);
      try {
        await flushDesktop();
        const { invoke } = await import('@tauri-apps/api/core');
        await invoke('finish_close');
      } catch (e) { if (active) { setClosing(false); setError(`The app is still open because saving failed. ${String(e)}`); } }
    };
    window.addEventListener('gh3d-before-close', close);
    return () => { active = false; window.removeEventListener('gh3d-before-close', close); };
  }, []);
  if (!ready) return <div role={error ? 'alert' : 'status'} style={{ padding: 32 }}>{error || 'Opening local projects…'}{error && <button onClick={() => window.location.reload()}>Retry</button>}</div>;
  return <>{closing && <div role="status" style={{ position: 'fixed', inset: 0, zIndex: 100000, background: '#132025ee', color: 'white', padding: 40 }}>Saving before closing…</div>}{error && <div role="alert" style={{ padding: 12, background: '#5b2525', color: 'white' }}>{error} <button onClick={() => window.dispatchEvent(new Event('gh3d-before-close'))}>Retry save and close</button> <button onClick={() => setError('')}>Dismiss</button></div>}{children}</>;
}
