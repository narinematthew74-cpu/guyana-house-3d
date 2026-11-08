"""Inference-only fallback: no labels, image identity or evaluation scores accepted."""
from .stage6a_validation import band_contacts
from ..to_house import validate_house

def features(output):
    h=output['house'];b=band_contacts(h)
    return {'valid':not validate_house(h),'walls':len(h['walls']),
        'components':b['connectedBandComponents'],'openings':len(h['openings']),
        'centrelineContacts':sum(c['kind']=='centerline-intersection' for c in b['contacts']),
        'rooms':len(h['rooms'])}

def choose(a,b,c,rule,*,preserved=True):
    f={k:features(v) for k,v in [('A',a),('B',b),('C',c)]}
    selected='C';reasons=[]
    if rule!='always-refined':
        if not f['C']['valid'] or not preserved:
            selected='B' if f['B']['valid'] else 'A';reasons.append('invalid-or-opening-preservation-failure')
        elif rule=='guarded-variant-comparison' and f['C']['components']>f['B']['components']:
            selected='B';reasons.append('more-disconnected-band-components-than-full-plan-baseline')
    if rule not in ('always-refined','validity-only','guarded-variant-comparison'):raise ValueError(rule)
    return {'selected':selected,'reasons':reasons or ['no-inference-time-fallback-trigger'],
        'features':f,'calibratedConfidence':None,'groundTruthUsed':False,
        'note':'Geometry validity and component counts do not establish architectural correctness. No automatic production switching.'}
