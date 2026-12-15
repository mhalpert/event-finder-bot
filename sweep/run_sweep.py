#!/usr/bin/env python3
"""Upsert a sweep's candidates into events.db (through db.py only).

Inputs: sweep/data/cand_auto.json (normalize.py) + cand_extra.json (the model's own finds) (candidate dicts: title, iso, src, url, venue, cost, remote, organizer, raw),
optional sweep/data/picks.json: [[title_regex, fit, decision, format, why], ...] for the bot's own per-event judgments this run.
Usage: python3 run_sweep.py [dry]       dry = print what would happen, write nothing.
All rules come from the DB: bot_rules (score.*, src.*), preferences via score.py. Ends with a dedupe/merge pass (dedupe.py).
"""
import json, re, sys, os
from datetime import datetime, timezone
from pathlib import Path
os.environ.setdefault('EVENT_FINDER_ACTOR', 'Event Finder')
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent)); sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE / 'sources'))
import db as D
import match as M
DRY = len(sys.argv) > 1 and sys.argv[1] == 'dry'
RUN = D.CURRENT_RUN or (D.connect().execute("select max(id) from sweep_runs").fetchone()[0])
import judge as J
NOW_ET = datetime.now(timezone.utc).astimezone(D.ET)


FMT={'hackathon':'hackathon','demo':'demo','workshop':'workshop','panel':'panel','mixer':'mixer','dinner':'dinner','other':'other','social':'social'}
stats=dict(seen=0,created=0,updated=0,rej=0,high=0,rec=0,cand=0,passed=0)
created_titles=[]
DEAD_REASON = D.bot_rule('src.dead_reason', "Likely dead: organizer page is gone")   # bot_rules src.dead_link
PROTECTED = tuple(D.bot_rule('src.protected_statuses', ['pending', 'waitlisted', 'confirmed', 'attended']))   # never auto-skip
stats['dead'] = 0
def mark_dead(eid, title, organizer, starts_at, decision, reason, status):
    """Dead-link rule: decision pass/reject, status skipped, reason DEAD_REASON. Helpers only."""
    if status in PROTECTED:
        D.log('reviewed', f"'{title}': {DEAD_REASON}, but status is {status}; left for the owner to decide.", event_id=eid)
        return
    dec = decision if decision in ('pass', 'reject') else 'pass'
    why = reason or ''
    if DEAD_REASON not in why:
        why = (why + ' [' + DEAD_REASON + ']').strip()
    D.upsert_event(quiet=True, title=title, organizer=organizer, starts_at=starts_at, decision=dec, decision_reason=why, last_checked_at=D.now())
    D.set_status(eid, 'skipped', evidence=DEAD_REASON)
    stats['dead'] += 1
import aggregator as AGG
def gg_resolve(c):
    return AGG, AGG.resolve_candidate(c)
def is_gg_cand(c):
    return AGG.is_aggregator(c.get('url'))
def ism(c): return bool(re.search(r'\$\d',c.get('cost','') or ''))
DBTITLE_PREFIX=True
from delta import pool_dedupe   # same event from several feeds in this sweep -> one candidate (owner-picked calendars win)
POOL, _feed_dups = pool_dedupe(M.cand)
for c in POOL:
    r=M.find(c)
    stats['seen']+=1
    if r:
        dead = False
        if is_gg_cand(c):
            _, _note = gg_resolve(c)
            dead = bool(c.get('likely_dead'))
        if DRY:
            if dead: print('DEAD', c['title'][:60], '|', _note)
            continue
        # refresh only: touch last_checked_at, keep every curated field (except the dead-link rule below)
        eid,created=D.upsert_event(quiet=True,title=r['title'],organizer=r['organizer'],starts_at=r['starts_at'],last_checked_at=D.now())
        assert not created, ('unexpected create',r['title'])
        if dead:
            _row = D.connect().execute("select decision,decision_reason,status from events where id=?", (eid,)).fetchone()
            mark_dead(eid, r['title'], r['organizer'], r['starts_at'], _row['decision'], _row['decision_reason'], _row['status'])
        stats['updated']+=1; continue
    # Aggregators are discovery only: resolve the link to the organizer's page and take venue/time/price from there.
    gg_note = ''
    if is_gg_cand(c):
        GG, gg_note = gg_resolve(c)
        if not DRY:
            _dup = D.connect().execute("select id,title,organizer,starts_at,decision,decision_reason,status from events where source_url=? or registration_url=?", (c['url'], c['url'])).fetchone()
            if _dup and not GG.is_gg(c['url']):   # already tracked under its real URL: refresh only
                D.upsert_event(quiet=True, title=_dup['title'], organizer=_dup['organizer'], starts_at=_dup['starts_at'], last_checked_at=D.now())
                if c.get('likely_dead'):
                    mark_dead(_dup['id'], _dup['title'], _dup['organizer'], _dup['starts_at'], _dup['decision'], _dup['decision_reason'], _dup['status'])
                stats['updated'] += 1; continue
    fit,dec,fmt,why=J.first_pass(c, NOW_ET)
    if dec=='reject': stats['rej']+=1
    elif dec=='pass': stats['passed']+=1
    elif dec=='recommend': stats['rec']+=1
    else: stats['cand']+=1
    if gg_note: why = (why + ' ' + gg_note).strip()
    if c.get('likely_dead'):   # dead-link rule (bot_rules src.dead_link)
        if dec not in ('pass', 'reject'): dec = 'pass'
        if DEAD_REASON not in why: why = (why + ' [' + DEAD_REASON + ']').strip()
    row=dict(title=c['title'],organizer=(c.get('organizer') or None),source=c['src'],source_url=c['url'],registration_url=c['url'],starts_at=c['iso'],venue=c['venue'] or None,
             is_remote=c['remote'],cost_text=(c.get('cost') or None),is_paid=(True if ism(c) else (False if (c.get('cost') or '').lower()=='free' else None)),
             format=FMT.get(fmt,'other'),fit=fit,decision=dec,decision_reason=why,summary=(c.get('raw') or '')[:200] or None,
             last_checked_at=D.now(),internal_notes='Sweep run %s (%s). Source listing: %s'%(RUN,D.get_mode('overall'),c['src']))
    if DRY: print(dec,fit,c['iso'][5:16],c['title'][:60],'|',why[:70]); continue
    eid,created=D.upsert_event(quiet=True,**row)
    if created: stats['created']+=1; created_titles.append((eid,c['title']))
    else: stats['updated']+=1
    if c.get('likely_dead'):
        _st = D.connect().execute("select status from events where id=?", (eid,)).fetchone()['status']
        if _st in PROTECTED:
            D.log('reviewed', f"'{c['title']}': {DEAD_REASON}, but status is {_st}; left for the owner to decide.", event_id=eid)
        else:
            D.set_status(eid, 'skipped', evidence=DEAD_REASON); stats['dead'] += 1
print(stats)
if not DRY:
    json.dump(created_titles,open(HERE/'data'/'created.json','w'))
    import dedupe
    _done, _amb = dedupe.run(apply=True)
    _soon = [a for a in _amb if a['day'] >= NOW_ET.strftime('%Y-%m-%d')]
    print('dedupe: merged', len(_done), '| ambiguous upcoming pairs', len(_soon))
    for a in _soon: print('  AMBIGUOUS', a['day'], a['keep_title'][:50], '?', a['drop_title'][:50])
