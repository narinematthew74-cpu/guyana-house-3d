from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage5e_data import WORK,read,dump,sha,protected
from ghai.realworld.stage5e_metrics import baseline_cases,metrics
if __name__=='__main__':
    assert read(WORK/'baseline-gate.json')['passed'];protected()
    result={}
    for cohort,directory in [('legacy',WORK/'baseline-real-v1'),('independent',WORK/'baseline-independent-v1')]:
        cases=baseline_cases(directory);result[cohort]=metrics(cases)
        dump(WORK/('baseline-'+cohort+'-cases.json'),cases)
    for label,expected in [('door',15),('window',53)]:
        assert result['legacy']['legacy']['perClass'][label]['matched']==expected
    dump(WORK/'baseline-metrics.json',{'passed':True,'cohorts':result,'trainingPerformed':False,'productionChanged':False})
    protected();print('Baseline native and standard COCO metrics sealed')
