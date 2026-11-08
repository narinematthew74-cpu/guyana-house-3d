"""Fail-closed proposed Stage 4B evaluation gates. Can never promote a checkpoint."""
import math

POLICY={'maxWallIoUDrop':.005,'maxWindowIoUDrop':.005,'maxCriticalF1Drop':.01,'maxCriticalPRDrop':.01,
        'minRealDrawingHouses':20,'minGuyaneseCaribbeanHouses':10,'minMeanRealIoUGain':.01,
        'maxValidityDrop':.01,'minValidity':.98,'maxCorrectionEffortIncrease':0.,'seeds':3}


def paired_bootstrap(baseline,candidate,seed=42,repeats=2000):
    """Paired independent-house mean gain interval; never bootstrap correlated crops as houses."""
    import numpy as np
    if set(baseline)!=set(candidate) or len(baseline)<2:
        raise ValueError('At least two identical independent house IDs required')
    delta=np.array([candidate[k]-baseline[k] for k in sorted(baseline)],dtype=float)
    if not np.isfinite(delta).all():raise ValueError('Nonfinite paired scores')
    if any(not 0<=scores[k]<=1 for scores in (baseline,candidate) for k in scores):
        raise ValueError('Paired accuracy scores must be fractions in [0,1]')
    if repeats<100:raise ValueError('Too few bootstrap resamples')
    rng=np.random.default_rng(seed)
    samples=np.mean(delta[rng.integers(0,len(delta),size=(repeats,len(delta)))],axis=1)
    return {'houses':len(delta),'seed':seed,'resamples':repeats,'meanGain':float(delta.mean()),
            'lower95':float(np.quantile(samples,.025)),'upper95':float(np.quantile(samples,.975)),
            'limitation':'Caller must establish independent house grouping; interval does not cure domain or annotation bias.'}


def evaluate(baseline,candidate,policy=None):
    p=policy or POLICY;errors=[]
    for key in ('manifestSha256','caseIds','houseGroups','annotationSha256','preprocessingVersion','metricVersion'):
        if not baseline.get(key) or baseline.get(key)!=candidate.get(key):errors.append(f'Unmatched or missing evaluation identity: {key}')
    cases=candidate.get('caseIds');groups=candidate.get('houseGroups')
    if not isinstance(cases,list) or not all(isinstance(c,str) and c for c in cases) or len(set(cases))!=len(cases):
        errors.append('Invalid or duplicate evaluation case IDs');cases=[]
    if not isinstance(groups,dict) or not isinstance(cases,list) or set(groups)!=set(cases) or not all(isinstance(g,str) and g for g in groups.values()):
        errors.append('Missing reviewed case-to-house grouping');groups={}
    real=candidate.get('realHouseIds');regional=candidate.get('guyaneseCaribbeanHouseIds')
    for key,ids in (('realDrawingHouses',real),('guyaneseCaribbeanHouses',regional)):
        if not isinstance(ids,list) or not all(isinstance(v,str) for v in ids) or len(set(ids))!=len(ids) or len(ids)!=candidate.get(key) or not set(ids)<=set(groups.values()):
            errors.append(f'Coverage does not match reviewed house IDs: {key}')
    if isinstance(real,list) and isinstance(regional,list) and all(isinstance(v,str) for v in real+regional) and not set(regional)<=set(real):
        errors.append('Regional house IDs must be a subset of real drawings')
    for key in ('leakageAuditPassed','independentReviewPassed','licensedSourcesVerified','reproducibilityPassed'):
        if candidate.get(key) is not True:errors.append(f'Missing verified prerequisite: {key}')
    for key,minimum in (('realDrawingHouses',p['minRealDrawingHouses']),('guyaneseCaribbeanHouses',p['minGuyaneseCaribbeanHouses']),('seeds',p['seeds'])):
        if not isinstance(candidate.get(key),int) or candidate[key]<minimum:errors.append(f'Insufficient coverage: {key}')
    checks={'wallIoU':('maxWallIoUDrop',None),'windowIoU':('maxWindowIoUDrop',None),
            'wallF1':('maxCriticalF1Drop',None),'windowF1':('maxCriticalF1Drop',None),
            'wallPrecision':('maxCriticalPRDrop',None),'wallRecall':('maxCriticalPRDrop',None),
            'windowPrecision':('maxCriticalPRDrop',None),'windowRecall':('maxCriticalPRDrop',None),
            'validReconstructionRate':('maxValidityDrop','minValidity'),
            'structuralValidityRate':('maxValidityDrop','minValidity')}
    def number(obj,key):
        metrics=obj.get('metrics')
        value=metrics.get(key) if isinstance(metrics,dict) else None
        if isinstance(value,bool) or not isinstance(value,(float,int)) or not math.isfinite(value):
            errors.append(f'Missing/invalid metric: {key}');return None
        if value<0 or (key!='reviewedCorrectionEventsPerHouse' and value>1):
            errors.append(f'Metric outside valid range: {key}');return None
        return value
    for metric,(drop,floor) in checks.items():
        a,b=number(baseline,metric),number(candidate,metric)
        if a is not None and b is not None and (b<a-p[drop] or (floor and b<p[floor])):errors.append(f'Critical regression: {metric}')
    a,b=number(baseline,'realDrawingMeanIoU'),number(candidate,'realDrawingMeanIoU')
    if a is not None and b is not None and b-a<p['minMeanRealIoUGain']:errors.append('Real-drawing gain below proposed minimum')
    a,b=number(baseline,'reviewedCorrectionEventsPerHouse'),number(candidate,'reviewedCorrectionEventsPerHouse')
    if a is not None and b is not None and b>a+p['maxCorrectionEffortIncrease']:errors.append('Reviewed correction effort increased')
    interval=candidate.get('pairedHouseBootstrapGainLower95')
    if isinstance(interval,bool) or not isinstance(interval,(int,float)) or not math.isfinite(interval) or not 0<interval<=1:
        errors.append('No positive paired house-level gain interval')
    return {'schema':'ghx.stage4a-gates/1','evaluationPassed':not errors,'errors':errors,
            'promotionAllowed':False,'trainingAuthorized':False,
            'approvalRequired':'Stage 4B training approval; separate explicit model replacement approval',
            'policyStatus':'Proposed review thresholds; not guarantees of statistical power or architectural safety.'}
