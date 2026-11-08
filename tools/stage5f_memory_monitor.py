"""Passive Windows peak-memory sampling of Python children of OUR test service.

No process creation/termination, no new inference, no memory-content reading.
"""
from ctypes import wintypes as w
import ctypes as c
import argparse,json,time
from datetime import datetime,timezone
from pathlib import Path

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--parent',type=int,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--done',type=Path,required=True);a=p.parse_args()
    class Entry(c.Structure):
        _fields_=[('size',w.DWORD),('usage',w.DWORD),('pid',w.DWORD),('heap',c.c_size_t),('module',w.DWORD),('threads',w.DWORD),('parent',w.DWORD),('priority',w.LONG),('flags',w.DWORD),('name',w.WCHAR*260)]
    class Memory(c.Structure):
        _fields_=[('size',w.DWORD),('faults',w.DWORD)]+[(k,c.c_size_t) for k in ('peakRss','rss','peakPaged','paged','peakNonPaged','nonPaged','pagefile','peakPagefile')]
    kernel=c.WinDLL('kernel32',use_last_error=True);psapi=c.WinDLL('psapi',use_last_error=True)
    kernel.CreateToolhelp32Snapshot.argtypes=[w.DWORD,w.DWORD];kernel.CreateToolhelp32Snapshot.restype=w.HANDLE
    kernel.Process32FirstW.argtypes=[w.HANDLE,c.POINTER(Entry)];kernel.Process32NextW.argtypes=[w.HANDLE,c.POINTER(Entry)]
    kernel.OpenProcess.argtypes=[w.DWORD,w.BOOL,w.DWORD];kernel.OpenProcess.restype=w.HANDLE
    kernel.CloseHandle.argtypes=[w.HANDLE];kernel.GetExitCodeProcess.argtypes=[w.HANDLE,c.POINTER(w.DWORD)]
    psapi.GetProcessMemoryInfo.argtypes=[w.HANDLE,c.POINTER(Memory),w.DWORD]
    root=kernel.OpenProcess(0x1000,False,a.parent)
    if not root:raise RuntimeError('Cannot open the explicitly selected test service')
    started=datetime.now(timezone.utc).isoformat();begin=time.perf_counter();seen={};snapshots=0;denied=0
    try:
        while time.perf_counter()-begin<1200 and not a.done.exists():
            code=w.DWORD()
            if not kernel.GetExitCodeProcess(root,c.byref(code)) or code.value!=259:break
            handle=kernel.CreateToolhelp32Snapshot(2,0);entry=Entry();entry.size=c.sizeof(entry);processes=[]
            try:
                ok=kernel.Process32FirstW(handle,c.byref(entry))
                while ok:
                    processes.append((entry.pid,entry.parent,entry.name));ok=kernel.Process32NextW(handle,c.byref(entry))
            finally:kernel.CloseHandle(handle)
            family={a.parent}
            for _ in range(5):
                expanded=family|{pid for pid,parent,_ in processes if parent in family}
                if expanded==family:break
                family=expanded
            for pid,parent,name in processes:
                if pid not in family or not name.lower().startswith('python'):continue
                handle=kernel.OpenProcess(0x410,False,pid)
                if not handle:denied+=1;continue
                try:
                    memory=Memory();memory.size=c.sizeof(memory)
                    if psapi.GetProcessMemoryInfo(handle,c.byref(memory),memory.size):
                        record=seen.setdefault(str(pid),{'pid':pid,'samples':0,'peakWorkingSetBytes':0,'firstSeenUtc':datetime.now(timezone.utc).isoformat()})
                        record['samples']+=1;record['peakWorkingSetBytes']=max(record['peakWorkingSetBytes'],memory.peakRss)
                finally:kernel.CloseHandle(handle)
            snapshots+=1;time.sleep(.2)
    finally:kernel.CloseHandle(root)
    result={'completed':True,'testServicePid':a.parent,'startedUtc':started,'seconds':time.perf_counter()-begin,
        'snapshots':snapshots,'pythonChildren':list(seen.values()),'accessDeniedSamples':denied,
        'maximumObservedPythonPeakWorkingSetBytes':max((r['peakWorkingSetBytes'] for r in seen.values()),default=None),
        'scope':'Subset of controlled installed-API requests after passive sampling began; not the browser/whole-system memory, not all12 requests. No new inference.'}
    a.output.write_text(json.dumps(result,indent=2),encoding='utf-8');print('Passive installed-service Python memory samples saved',flush=True)
