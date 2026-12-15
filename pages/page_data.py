"""Page data for the master calendar, read-only from events.db (no template, no file writes).

build_events(conn, today, win_start, win_end) returns one dict per event in the window, with the long field names the
push script compacts:
per-event history = status_history + this event's activity_log (feedback, button presses, emails) + the score line,
capped at 10 lines with emails kept first, merged duplicates followed to the kept row."""
import json, re
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import settings as CFG  # noqa: E402
ET = CFG.TZ
c = None        # sqlite3 connection (row_factory=Row), set by build_events
TODAY = None    # datetime.date, set by build_events

def ids_for(eid):
    # this event plus every duplicate merged into it (db.merge_events), so history follows the kept row
    out=[eid];todo=[eid]
    while todo:
        cur=todo.pop()
        for x in c.execute("select id from events where merged_into=?",(cur,)): out.append(x[0]);todo.append(x[0])
    return json.dumps(out)
def tr(s,n):
    if not s: return ''
    s=re.sub(r'\s+',' ',str(s)).strip()
    return s if len(s)<=n else s[:n-1].rstrip()+'…'

def etf(ts):
    d=datetime.strptime(ts,'%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=timezone.utc).astimezone(ET)
    return d.strftime('%b %-d %-I:%M %p')
def clean(s,n):
    s=re.sub(r'https?://\S+','',str(s or ''))
    s=re.sub(r"^Owner said about '.*?': ",'',s)
    s=re.sub(r'\s+',' ',s).strip(' :;,(')
    s=re.sub(r'\(\s*\)','',s).strip()
    return s if len(s)<=n else s[:n-1].rstrip()+'…'
FMT='%Y-%m-%dT%H:%M:%SZ'
MON={m:i for i,m in enumerate(['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'],1)}
def email_ts(summary,at):
    # Email rows are logged when the bot saw them; the real receipt time is quoted at the start of the summary ("Gmail Jan 13 4:10 PM ...").
    m=re.match(r'Gmail (\w{3}) (\d{1,2})(?: (\d{1,2}):(\d{2}) (AM|PM))?',summary or '')
    if not m or m.group(1) not in MON: return at
    h=int(m.group(3) or 12)%12+(12 if (m.group(5) or 'PM')=='PM' else 0); mi=int(m.group(4) or 0)
    mo=MON[m.group(1)]; yr=TODAY.year if mo<=TODAY.month+2 else TODAY.year-1
    d=datetime(yr,mo,int(m.group(2)),h,mi,tzinfo=ET).astimezone(timezone.utc)
    return d.strftime('%Y-%m-%dT%H:%M:%SZ')
def email_text(summary):
    m=re.search(r"from (.*?), '.*': (.*?)\.?$",summary or '')
    return ('Email from '+m.group(1)[:26]+': '+m.group(2)[:70]) if m else 'Email: '+clean(summary,90)
def hist(r,cap=10):
    # Per-event history, oldest to newest, read-only: status_history + this event's activity_log (feedback, override presses, emails) + current fit/decision.
    # Each item: (ts, order, text, url, priority). url comes from activity_log.evidence_url (Gmail links are labelled "email" by the page, others "page").
    # Priority decides what survives the cap: emails first, then status changes and the owner's input, then the score line and "Found".
    eid=r['id'];IDS=ids_for(eid);items=[]
    fd='Score: fit '+(r['fit'] or 'unscored')+', decision '+(r['decision'] or 'none').replace('_',' ')
    rs=clean(re.sub(r'\[Links to[^\]]*\]','',r['decision_reason'] or ''),70)
    if rs: fd+=': '+rs
    items.append(('',0,fd,'',2))
    chg=[(a['at'],a['evidence_url']) for a in c.execute("select at,evidence_url from activity_log where event_id in (select value from json_each(?)) and action='status_changed' and evidence_url is not null",(IDS,))]
    for h in c.execute("select from_status,to_status,evidence,changed_at from status_history where event_id in (select value from json_each(?)) order by changed_at,id",(IDS,)):
        if h['from_status'] is None:
            ev0=clean(h['evidence'],70)
            t='Found'+(': '+('added by a sweep' if ev0.startswith('created by upsert_event') else ev0) if ev0 else '')
            pr=3
        else:
            t=h['from_status']+' → '+h['to_status']+(': '+clean(h['evidence'],80) if h['evidence'] else '')
            pr=1
        u=''
        for at,url in chg:
            if abs((datetime.strptime(at,FMT)-datetime.strptime(h['changed_at'],FMT)).total_seconds())<=5: u=url;break
        items.append((h['changed_at'],1,t,u,pr))
    rows=list(c.execute("select at,action,summary,evidence_url from activity_log where event_id in (select value from json_each(?)) and (action in ('owner_feedback','email_received') or (action='note' and summary like 'Owner pressed%')) order by at,id",(IDS,)))
    linked=any(a['action']=='email_received' and a['evidence_url'] for a in rows)
    for a in rows:
        url=a['evidence_url'] or ''
        if a['action']=='owner_feedback': t='You: '+clean(a['summary'],90);ts=a['at'];pr=1
        elif a['action']=='email_received':
            if linked and not url: continue  # older rolled-up email notes are superseded by the per-email linked rows
            t=email_text(a['summary']);ts=email_ts(a['summary'],a['at']);pr=0
        else:
            m=re.match(r"Owner pressed (.*?) on '",a['summary']); t='You pressed '+(m.group(1) if m else 'a button');ts=a['at'];pr=1
        items.append((ts,2,t,url,pr))
    items.sort(key=lambda x:(x[0],x[1]))
    lines=[];seen=set()
    for ts,_,t,u,pr in items:
        l=(etf(ts)+': '+t) if ts else t
        if l in seen: continue
        seen.add(l);lines.append((l,u,pr,len(lines)))
    if len(lines)>cap:
        keep=sorted(sorted(lines,key=lambda x:(x[2],-x[3]))[:cap-1],key=lambda x:x[3])
        lines=[('+'+str(len(lines)-len(keep))+' earlier','',9,-1)]+keep
    return [x[0] for x in lines],[x[1] for x in lines]

def _scrub(v):
    return v


def build_events(conn, today, win_start, win_end):
    global c, TODAY
    c = conn; TODAY = today; WIN_START = win_start; WIN_END = win_end
    out = []
    for r in c.execute("select * from events where starts_at is not null and merged_into is null order by starts_at"):
        s=datetime.strptime(r['starts_at'],'%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=timezone.utc).astimezone(ET)
        ds=s.strftime('%Y-%m-%d')
        if ds<WIN_START or ds>WIN_END: continue
        st,dec=r['status'],r['decision']
        if st=='confirmed':k='G'
        elif st=='attended':k='E'
        elif st=='pending':k='A'
        elif st=='waitlisted':k='W'
        elif st=='full':k='F'
        elif st in('declined','withdrawn'):k='C'
        elif st=='access_failed':k='D'
        elif st=='skipped':k='X'
        elif dec in('recommend','request'):k='R'
        elif dec in('candidate','ask_owner'):k='M'
        else:k='X'
        sh=-1 if r['starts_at_is_date_only'] else round(s.hour+s.minute/60,2)
        eh=-1
        if r['ends_at'] and sh>=0:
            e=datetime.strptime(r['ends_at'],'%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=timezone.utc).astimezone(ET)
            if e.strftime('%Y-%m-%d')==ds: eh=round(e.hour+e.minute/60,2)
        gray=(k=='X')
        ev=c.execute("select evidence from status_history where event_id=? and to_status!='discovered' order by rowid desc limit 1",(r['id'],)).fetchone()
        em=c.execute("select at,summary from activity_log where event_id=? and action='email_received' order by id desc limit 1",(r['id'],)).fetchone()
        pg=re.search(r'Event page check[^|]*',r['internal_notes'] or '')
        cost=r['cost_text'] or ('Free' if r['is_paid']==0 else ('Paid' if r['is_paid']==1 else ''))
        _h=hist(r)
        out.append(dict(x=r['id'],i=r['id'][:8],d=ds,k=k,s=sh,e=eh,t=tr(r['title'],90),o=tr(r['organizer'],80),v=tr(r['venue'],110),n=tr(r['neighborhood'],40),r=r['is_remote'],f=r['fit'] or '',dc=dec,st=st,
          why=tr(r['decision_reason'],110 if gray else 170),u=r['registration_url'] or r['source_url'] or '',c=tr(cost,60),sm=tr(r['summary'],140 if gray else 380),
          pg=tr(pg.group(0) if pg else '',160),ev=tr(('Email evidence: '+em['summary']) if em else (ev['evidence'] if ev else ''),220),cf='' if gray else tr(r['conflicts'],200),hb='' if gray else tr(r['home_by_check'],200),na='' if gray else tr(r['next_action'],160),fb=tr(r['owner_feedback'],220),src=r['source'],h=_h[0],hl=_h[1]))
    return [{k: _scrub(v) for k, v in o.items()} for o in out]
