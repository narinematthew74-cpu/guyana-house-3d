'use client';
import { useEffect, useState } from 'react';
import { desktopRequest, DesktopProjectRepository } from '@/lib/desktopClient';
import { parseProjectText } from '@/lib/projectDocument';
import type { ProjectSummary } from '@/lib/projectRepository';

export function DesktopDataSettings() {
  const [directory, setDirectory] = useState('');
  const [projects, setProjects] = useState<ProjectSummary[]>([]);
  const [id, setId] = useState(''), [backups, setBackups] = useState<string[]>([]);
  const [selected, setSelected] = useState(''), [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    void Promise.all([desktopRequest<{ dataDirectory: string }>('status'), desktopRequest<ProjectSummary[]>('recovery')])
      .then(([status, recovery]) => { setDirectory(status.dataDirectory); setProjects(recovery); })
      .catch(e => setMessage(String(e)));
  }, []);
  const choose = async (project: string) => {
    setId(project); setSelected(''); setBackups([]); setMessage('');
    if (project) try { setBackups(await desktopRequest<string[]>('backups', {}, { id: project })); } catch (e) { setMessage(String(e)); }
  };
  const restore = async () => {
    setBusy(true); setMessage('');
    try {
      const document = await desktopRequest<unknown>('backup', {}, { id, name: selected });
      const { project } = parseProjectText(JSON.stringify(document));
      await new DesktopProjectRepository().save(project);
      setMessage(`Restored ${project.name}. Open it from My Projects. Any previous saved version has been backed up.`);
      setSelected('');
    } catch (e) { setMessage(String(e)); }
    finally { setBusy(false); }
  };
  return <div>
    <p>Projects, prepared drawing images and preferences are saved on this computer. Core import and editing work offline. Maps and place search need an internet connection.</p>
    <p>Data folder: <code>{directory || 'Loading…'}</code></p>
    <p>The five most recent previous saves are retained per project, including before deletion. Copy the whole data folder for an external backup. To migrate a browser project, open Editor → Projects → Import and choose its exported .project.json file. Older exports may not contain source drawing images.</p>
    <label>Recover a previous save <select value={id} onChange={e => void choose(e.target.value)}><option value="">Choose a project</option>{projects.map(p => <option key={p.id} value={p.id}>{p.name}</option>)}</select></label>
    {backups.length > 0 && <><label> Saved version <select value={selected} onChange={e => setSelected(e.target.value)}><option value="">Choose a version</option>{backups.map(b => <option key={b} value={b}>{new Date(Number(b.split('-')[0])).toLocaleString()}</option>)}</select></label><button disabled={!selected || busy} onClick={() => void restore()}>Restore selected version</button></>}
    {message && <p role="status">{message}</p>}
  </div>;
}
