#!/usr/bin/env python3
"""Copy back sessions that `chronicle index --rebuild` dropped because Claude Code
had already deleted their transcripts. Usage:
  python3 restore_lost_sessions.py OLD.db TARGET.db
Only adds sessions missing from TARGET; never changes rows TARGET already has.
Halves compactions on copied rows (old indexer counted each one twice).
Episode and agent ids are reserved and stable, so copied ids cannot collide."""
import sqlite3, sys, shutil, time
old, tgt = sys.argv[1], sys.argv[2]
shutil.copy2(tgt, tgt + ".pre-restore-" + time.strftime("%Y%m%d%H%M%S"))
t = sqlite3.connect(tgt)
t.execute("ATTACH DATABASE ? AS o", (old,))
lost = [r[0] for r in t.execute("SELECT id FROM o.sessions WHERE id NOT IN (SELECT id FROM main.sessions)")]
t.execute("CREATE TEMP TABLE lost(id TEXT PRIMARY KEY)")
t.executemany("INSERT INTO lost VALUES (?)", [(x,) for x in lost])
cols = lambda tb: ",".join(r[1] for r in t.execute(f"PRAGMA o.table_info({tb})"))
with t:
    c = cols("sessions").replace("compactions", "compactions/2")
    t.execute(f"INSERT INTO main.sessions ({cols('sessions')}) SELECT {c} FROM o.sessions WHERE id IN (SELECT id FROM lost)")
    c = cols("episodes").replace("compactions", "compactions/2")
    t.execute(f"INSERT INTO main.episodes ({cols('episodes')}) SELECT {c} FROM o.episodes WHERE session_id IN (SELECT id FROM lost) AND id NOT IN (SELECT id FROM main.episodes)")
    t.execute("CREATE TEMP TABLE eps AS SELECT id FROM o.episodes WHERE session_id IN (SELECT id FROM lost)")
    t.execute("INSERT INTO main.messages (episode_id,session_id,role,ts,text,kind) SELECT episode_id,session_id,role,ts,text,kind FROM o.messages WHERE session_id IN (SELECT id FROM lost)")
    t.execute("INSERT OR IGNORE INTO main.episode_projects SELECT * FROM o.episode_projects WHERE episode_id IN (SELECT id FROM eps)")
    t.execute("INSERT OR IGNORE INTO main.episode_terms SELECT * FROM o.episode_terms WHERE episode_id IN (SELECT id FROM eps)")
    t.execute("INSERT INTO main.episodes_fts (rowid,title,opening_prompt,body) SELECT rowid,title,opening_prompt,body FROM o.episodes_fts WHERE rowid IN (SELECT id FROM eps)")
    t.execute("CREATE TEMP TABLE ags AS SELECT id FROM o.agent_runs WHERE id NOT IN (SELECT id FROM main.agent_runs) AND path NOT IN (SELECT path FROM main.agent_runs)")
    t.execute(f"INSERT INTO main.agent_runs ({cols('agent_runs')}) SELECT {cols('agent_runs')} FROM o.agent_runs WHERE id IN (SELECT id FROM ags)")
    t.execute("INSERT INTO main.agents_fts (rowid,prompt,result) SELECT rowid,prompt,result FROM o.agents_fts WHERE rowid IN (SELECT id FROM ags)")
    t.execute("INSERT OR IGNORE INTO main.projects SELECT * FROM o.projects")
n = lambda q: t.execute(q).fetchone()[0]
print(f"restored {len(lost)} sessions, {n('SELECT count(*) FROM eps')} episodes, {n('SELECT count(*) FROM ags')} agent runs")
print("now:", n("SELECT count(*) FROM main.episodes"), "episodes,", n("SELECT count(*) FROM main.agent_runs"), "agent runs,",
      n("SELECT sum(compactions) FROM main.episodes"), "compactions")
