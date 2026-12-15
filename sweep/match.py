"""Fuzzy match of sweep candidates to existing rows (read-only). Used by delta.py and run_sweep.py."""
import json,re,sqlite3,sys
from pathlib import Path
_HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(_HERE.parent))
import settings as CFG
from datetime import datetime,timezone
from zoneinfo import ZoneInfo
ET=CFG.TZ
import os
from datetime import timedelta
DATA=str(_HERE/'data')+'/'
cand=[x for f in ('cand_auto.json','cand_extra.json') if os.path.exists(DATA+f) for x in json.load(open(DATA+f))]
import db as _DB
c=sqlite3.connect('file:%s?mode=ro'%_DB.DB_PATH,uri=True);c.row_factory=sqlite3.Row
_now=datetime.now(timezone.utc)
_lo=(_now-timedelta(days=7)).strftime('%Y-%m-%dT%H:%M:%SZ'); _hi=(_now+timedelta(days=70)).strftime('%Y-%m-%dT%H:%M:%SZ')
# merged duplicates are excluded so a candidate always matches the kept row
db=[dict(r) for r in c.execute("select id,title,organizer,source,starts_at,venue,fit,decision,status,highlighted,source_url from events where merged_into is null and starts_at>=? and starts_at<?",(_lo,_hi))]
STOP=set('the a an of and x at to for in on with w by - meetup'.split())|CFG.TOPIC_STOPWORDS
def toks(s): return set(t for t in re.sub(r'[^a-z0-9]+',' ',s.lower()).split() if t not in STOP)
def etdate(iso):
    d=datetime.fromisoformat(iso.replace('Z','+00:00')); return d.astimezone(ET).date()
FALSE_POS=None
def find(cd):
    """The DB row a candidate already is (or None): fuzzy match, the false-positive list, then the prefix alias. Used by run_sweep.py and delta.py."""
    global FALSE_POS
    if FALSE_POS is None:
        FALSE_POS=set(_DB.bot_rule('score.match_false_positives', []))
    if cd['title'] in FALSE_POS: return None
    r,s=match(cd)
    if r is None:
        for x in db:
            if x['starts_at'] and abs((etdate(x['starts_at'])-etdate(cd['iso'])).days)<=1:
                a=re.sub(r'[^a-z0-9]+',' ',cd['title'].lower()).strip(); b=re.sub(r'[^a-z0-9]+',' ',x['title'].lower()).strip()
                if min(len(a),len(b))>=6 and (b.startswith(a) or a.startswith(b)): return x
    return r
def match(cd):
    d=etdate(cd['iso']); ct=toks(cd['title']); best=None;bs=0
    for r in db:
        if not r['starts_at']: continue
        rd=etdate(r['starts_at'])
        if abs((rd-d).days)>1: continue
        rt=toks(r['title']);
        if not rt or not ct: continue
        inter=len(rt&ct); s=inter/min(len(rt),len(ct)); j=inter/len(rt|ct)
        sc=max(j, s*0.9 if inter>=2 else 0)
        if sc>bs: bs=sc;best=r
    return (best,bs) if bs>=0.5 else (None,bs)
if __name__=='__main__':
    m=0;un=0
    for cd in cand:
        r,s=match(cd)
        if r: m+=1; print('MATCH %.2f'%s, cd['iso'][5:16], cd['title'][:50],'=>',r['title'][:55],r['status'],r['decision'])
        else: un+=1
    print(m,un)
