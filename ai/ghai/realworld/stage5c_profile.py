"""Temporary, restoring timing hooks around unchanged inference calculations."""
from contextlib import AbstractContextManager
import importlib
import time
from ..pilots.runtime import resources


class PhaseProfiler(AbstractContextManager):
    def __init__(self):self.calls={};self.originals=[]
    def __enter__(self):
        import torch
        self.before=resources();self.start=time.perf_counter()
        entries=[('ghai.nn.model','load_checkpoint','modelInitialization'),('ghai.nn.infer','load_gray','imageDecode'),
            ('ghai.nn.infer','rectify_page','pageRectification'),('ghai.nn.infer','deskew','deskew'),
            ('ghai.nn.infer','prepare_input','imagePreparation'),('ghai.nn.infer','small_probs','neuralInference'),
            ('ghai.nn.extract','extract','geometryExtraction'),('ghai.normalize','normalize','geometryNormalization'),
            ('ghai.to_house','to_house','houseReconstruction')]
        for mod,name,label in entries:
            module=importlib.import_module(mod);original=getattr(module,name);self.originals.append((module,name,original))
            def wrapper(*args,__fn=original,__label=label,**kwargs):
                begin=time.perf_counter()
                try:return __fn(*args,**kwargs)
                finally:self.calls.setdefault(__label,[]).append(time.perf_counter()-begin)
            setattr(module,name,wrapper)
        self.gpuAvailable=torch.cuda.is_available()
        return self
    def __exit__(self,*args):
        for module,name,original in reversed(self.originals):setattr(module,name,original)
        self.total=time.perf_counter()-self.start;self.after=resources()
        return False
    def result(self):
        total=sum(sum(times) for times in self.calls.values())
        return {'totalProductionSeconds':self.total,'phases':{key:{'seconds':sum(values),'calls':len(values)} for key,values in self.calls.items()},
            'otherSerializationDiagnosticsSeconds':max(0.,self.total-total),'resourcesBefore':self.before,'resourcesAfter':self.after,
            'gpuAvailable':self.gpuAvailable,'gpuMemoryBytes':None if not self.gpuAvailable else 'not sampled',
            'cpuMemoryNote':'Process RSS/peak RSS includes interpreter and diagnostics; not per-phase allocations.',
            'coldInterpreterImportIncluded':False,'productionCalculationsChanged':False}
