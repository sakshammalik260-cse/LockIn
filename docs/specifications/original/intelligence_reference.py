"""Illustrative pure functions. Not production model or trained weights."""
from math import isclose

def bkt_update(p, correct, slip=.10, guess=.20, transition=.10):
    if not all(0 < x < 1 for x in (p,slip,guess,transition)):
        raise ValueError("parameters must be within (0,1)")
    a,b=(1-slip,guess) if correct else (slip,1-guess)
    posterior=p*a/(p*a+(1-p)*b)
    return posterior+(1-posterior)*transition

def readiness(rows):
    """rows: (weight, target, probability or None); coverage separate."""
    total=sum(w for w,t,p in rows)
    assessed=[(w,t,p) for w,t,p in rows if p is not None]
    covered=sum(w for w,t,p in assessed)
    coverage=covered/total if total else 0
    score=100*sum(w*min(p/t,1) for w,t,p in assessed)/covered if coverage>=.30 and len(assessed)>=3 else None
    return score,coverage

def weekly(assessment,plan,revision,project,independent_count):
    vals=[(assessment,.40),(plan,.25),(revision,.20),(project,.15)]
    coverage=sum(w for v,w in vals if v is not None)
    return (100*sum(v*w for v,w in vals if v is not None)/coverage if coverage>=.60 and independent_count>=3 else None,coverage)

if __name__ == '__main__':
    p=bkt_update(.30,True)
    assert isclose(p,.6926829268292683)
    assert bkt_update(p,False)<p
    assert readiness([(1,.8,None)])[0] is None
    assert readiness([(1,.8,.8)]*3)==(100.,1.)
    assert weekly(1,None,None,None,3)[0] is None
    assert isclose(weekly(.8,.8,.8,.8,3)[0],80)
    print('6 reference assertions passed')
