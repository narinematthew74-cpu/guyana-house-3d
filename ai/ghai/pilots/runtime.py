"""CPU resource accounting and fail-closed pilot budgets."""
import ctypes
import os
import time


def resources():
    result={'processCpuSeconds':time.process_time(),'logicalCpus':os.cpu_count()}
    if os.name=='nt':
        from ctypes import wintypes
        class Memory(ctypes.Structure):
            _fields_=[('cb',wintypes.DWORD),('faults',wintypes.DWORD)]+[(k,ctypes.c_size_t) for k in
                ('peakRss','rss','peakPagedPool','pagedPool','peakNonpagedPool','nonpagedPool','pagefile','peakPagefile','privateBytes')]
        class Physical(ctypes.Structure):
            _fields_=[('length',wintypes.DWORD),('load',wintypes.DWORD)]+[(k,ctypes.c_ulonglong) for k in
                ('totalPhysical','availablePhysical','totalPagefile','availablePagefile','totalVirtual','availableVirtual','extendedVirtual')]
        m=Memory();m.cb=ctypes.sizeof(m)
        if not ctypes.windll.psapi.GetProcessMemoryInfo(ctypes.c_void_p(-1),ctypes.byref(m),m.cb):raise RuntimeError('Cannot read process memory')
        p=Physical();p.length=ctypes.sizeof(p)
        if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(p)):raise RuntimeError('Cannot read available memory')
        result.update(rssBytes=m.rss,peakRssBytes=m.peakRss,availablePhysicalBytes=p.availablePhysical,totalPhysicalBytes=p.totalPhysical)
    else:raise RuntimeError('Pilot memory guard currently verified for Windows only')
    return result


def check_budget(snapshot,run_seconds,total_seconds,max_run=180,max_total=720):
    if run_seconds>=max_run or total_seconds>=max_total:raise RuntimeError('Training time budget reached')
    if snapshot['rssBytes']>int(2.5*1024**3):raise RuntimeError('Pilot RSS exceeds 2.5 GiB')
    if snapshot['availablePhysicalBytes']<768*1024**2:raise RuntimeError('Available physical memory below 768 MiB')


def critical_changes(baseline,candidate,tolerance=.005):
    return [label for label in ('wall','window') if candidate[label]['iou'] is None or
            candidate[label]['iou']<baseline[label]['iou']-tolerance]
