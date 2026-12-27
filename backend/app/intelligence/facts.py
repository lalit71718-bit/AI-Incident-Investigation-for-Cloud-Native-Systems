"""The database query behind the scoring. One statement counts over all stored steps of the window; nothing in it is a sample.

`owner` is who a step belongs to. Normally the service that sent it. A call to a known service or a database that sent no step of its own
belongs to the called one: this is how a stopped service or database can be named."""
from .settings import SCORING as S, slower_sql

EXAMPLES, MAX_PATTERNS, MAX_CHAIN = 5, 2000, 8
MANY = 1_000_000  # more steps than can be stored. As a LIMIT it leaves nothing out, but PostgreSQL otherwise expects billions of rows from a recursion and prepares for them (measured: 1.5 s)
UNREACHABLE = r"connecterror|connection ?(refused|reset|timeout)|connect(ion)? timed? ?out|name or service not known|could not translate host|server closed the connection|no route to host|network is unreachable|econnrefused|enotfound|eai_again|status_?code.?unavailable"


def query(steps: str) -> str:
    """`steps` selects the spans of the run: id, trace_id, span_id, parent_span_id, service, name, kind, win, ts, dur, failed, db, peer, own_time, problem."""
    ids = f"(array_agg(id ORDER BY ts, id) FILTER (WHERE %s))[1:{EXAMPLES}]"
    first = "(array_agg(id ORDER BY ts, id) FILTER (WHERE %s))[1]"
    sha = "encode(sha256(convert_to(string_agg(%s, ',' ORDER BY %s), 'UTF8')), 'hex')"  # over all, so a snapshot can prove what was counted
    return f"""
WITH RECURSIVE
raw AS MATERIALIZED (SELECT DISTINCT ON (trace_id, span_id) * FROM ({steps}) r ORDER BY trace_id, span_id, id),
s AS MATERIALIZED (
  SELECT r.*, p.id AS pid, p.service AS pservice, p.ts AS pts, p.dur AS pdur, extract(epoch FROM r.ts)::float8 * 1000 AS a,
         CASE WHEN r.kind NOT IN ('client', 'producer') THEN NULL WHEN r.db IS NOT NULL THEN 'db:' || r.db WHEN r.peer = ANY(%(known)s) THEN r.peer WHEN split_part(r.peer, '.', 1) = ANY(%(known)s) THEN split_part(r.peer, '.', 1) END AS target
  FROM raw r LEFT JOIN raw p ON p.trace_id = r.trace_id AND p.span_id = r.parent_span_id AND p.id <> r.id),
answered AS (SELECT DISTINCT pid FROM s WHERE pservice <> service),
-- time covered by the steps below; steps side by side count once
covered AS (
  SELECT pid, sum(greatest(0, least(b, pb) - greatest(a, m, pa))) AS ms
  FROM (SELECT pid, a, a + dur AS b, extract(epoch FROM pts)::float8 * 1000 AS pa, extract(epoch FROM pts)::float8 * 1000 + pdur AS pb,
               max(a + dur) OVER (PARTITION BY pid ORDER BY a, id ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING) AS m
        FROM s WHERE pid IS NOT NULL AND dur IS NOT NULL) c GROUP BY pid),
x AS MATERIALIZED (
  SELECT s.*, greatest(0, s.dur - coalesce(c.ms, 0)) AS own, CASE WHEN s.target IS NOT NULL AND s.target <> s.service AND n.pid IS NULL THEN s.target ELSE s.service END AS owner,
         min(s.ts) OVER (PARTITION BY s.trace_id) >= %(start)s AS inside
  FROM s LEFT JOIN covered c ON c.pid = s.id LEFT JOIN answered n ON n.pid = s.id),
-- what is normal: per owner and kind of step, from the good steps of the earlier window
normal AS MATERIALIZED (
  SELECT owner, service, name, kind, percentile_cont(ARRAY[0.95]) WITHIN GROUP (ORDER BY dur) AS p95, percentile_cont(0.5) WITHIN GROUP (ORDER BY own) AS own
  FROM x WHERE win = 'earlier' AND NOT failed AND dur IS NOT NULL GROUP BY 1, 2, 3, 4 HAVING count(*) >= {S['requests']}),
y AS MATERIALIZED (
  SELECT x.*, n.own AS usual, coalesce({slower_sql('x.dur', 'n.p95[1]')}, false) AS long, x.owner <> x.service AS by_caller, x.kind IN ('server', 'consumer') OR x.owner <> x.service AS entry
  FROM x LEFT JOIN normal n USING (owner, service, name, kind)),
per AS (
  SELECT owner, win, by_caller, count(*) AS n, count(*) FILTER (WHERE failed) AS bad, count(*) FILTER (WHERE long) AS long, percentile_cont(0.95) WITHIN GROUP (ORDER BY dur) AS p95
  FROM y WHERE entry GROUP BY 1, 2, 3),
-- a step counts as slow only where the response time is abnormal (or at least 3 calls of a database are): single slow steps are noise
slow_owner AS MATERIALIZED (
  SELECT DISTINCT i.owner FROM per i JOIN per e ON e.owner = i.owner AND e.by_caller = i.by_caller AND e.win = 'earlier'
  WHERE i.win = 'incident' AND e.n >= {S['requests']}
    AND (i.n >= {S['requests']} AND {slower_sql('i.p95', 'e.p95')} OR i.owner LIKE 'db:%%' AND i.long >= {S['database_calls']} AND i.long * e.n >= {S['error_times']} * e.long * i.n)),
z AS MATERIALIZED (SELECT y.*, y.long AND o.owner IS NOT NULL AS slow, y.failed OR (y.long AND o.owner IS NOT NULL) AS bad FROM y LEFT JOIN slow_owner o USING (owner)),
steps AS (
  SELECT owner, win, by_caller, count(*) AS total, count(*) FILTER (WHERE failed) AS failed, count(*) FILTER (WHERE slow) AS slow,
         count(*) FILTER (WHERE failed AND problem ~* %(unreachable)s) AS unreachable, percentile_cont(0.95) WITHIN GROUP (ORDER BY dur) AS p95, {ids % 'bad'} AS ids, {sha % ('id::text', 'id')} AS sha
  FROM z WHERE entry GROUP BY 1, 2, 3),
-- from here on: the requests of the incident window that failed or were slow
hit AS MATERIALIZED (SELECT trace_id, bool_or(failed) AS failed, bool_or(slow) AS slow, min(ts) AS at FROM z WHERE inside GROUP BY 1 HAVING bool_or(bad)),
t AS MATERIALIZED (SELECT z.id, z.pid, z.trace_id, z.owner, z.failed, z.slow, z.bad, z.own, z.usual, p.owner AS powner FROM z JOIN hit USING (trace_id) LEFT JOIN x p ON p.id = z.pid),
-- every step above a failed one, each once
above AS (SELECT pid AS id FROM t WHERE failed AND pid IS NOT NULL UNION SELECT t.pid FROM above JOIN t ON t.id = above.id WHERE t.pid IS NOT NULL),
origin AS (SELECT trace_id, array_agg(DISTINCT owner ORDER BY owner) AS owners FROM t WHERE failed AND NOT EXISTS (SELECT 1 FROM (SELECT id FROM above LIMIT {MANY}) a WHERE a.id = t.id) GROUP BY 1),
-- from every bad step upwards, with the services passed on the way
up AS (
  SELECT id, ARRAY[owner] AS path FROM t WHERE bad
  UNION
  SELECT t.pid, CASE WHEN t.powner = up.path[cardinality(up.path)] THEN up.path ELSE up.path || t.powner END
  FROM up JOIN t ON t.id = up.id WHERE t.pid IS NOT NULL AND (t.powner = up.path[cardinality(up.path)] OR cardinality(up.path) < {MAX_CHAIN})),
met AS MATERIALIZED (SELECT up.id, up.path, t.trace_id FROM (SELECT * FROM up LIMIT {MANY}) up JOIN t ON t.id = up.id WHERE t.bad AND cardinality(up.path) > 1),
explained AS (SELECT DISTINCT id FROM met),
chains AS (SELECT path, count(DISTINCT trace_id) AS n, (array_agg(DISTINCT trace_id))[1:{EXAMPLES}] AS examples, {sha % ('DISTINCT trace_id', 'trace_id')} AS sha FROM met GROUP BY 1 ORDER BY 2 DESC, 1 LIMIT {MAX_PATTERNS}),
share AS MATERIALIZED (
  SELECT t.trace_id, t.owner, count(*) FILTER (WHERE t.bad) AS bad, count(*) FILTER (WHERE t.bad AND e.id IS NOT NULL) AS explained,
         CASE WHEN h.slow THEN coalesce(sum(greatest(0, t.own - t.usual)), 0) ELSE 0 END AS extra, CASE WHEN h.slow THEN coalesce(sum(t.own) FILTER (WHERE t.usual IS NULL), 0) ELSE 0 END AS unknown
  FROM t JOIN hit h USING (trace_id) LEFT JOIN explained e ON e.id = t.id GROUP BY t.trace_id, t.owner, h.slow),
shape AS MATERIALIZED (
  SELECT trace_id, array_agg(owner ORDER BY owner) AS owners, array_agg(owner ORDER BY owner) FILTER (WHERE extra > 0 AND extra * 4 >= total) AS slow_by
  FROM (SELECT *, sum(extra + unknown) OVER (PARTITION BY trace_id) AS total FROM share) q GROUP BY 1),
look AS MATERIALIZED (
  SELECT trace_id, h.at, dense_rank() OVER (ORDER BY h.failed, h.slow, coalesce(o.owners, '{{}}'), coalesce(p.slow_by, '{{}}'), p.owners) AS k, h.failed, h.slow, coalesce(o.owners, '{{}}') AS origins, coalesce(p.slow_by, '{{}}') AS slow_by, p.owners
  FROM hit h JOIN shape p USING (trace_id) LEFT JOIN origin o USING (trace_id)),
sums AS (SELECT k, json_agg(json_build_array(owner, bad, explained, extra, unknown) ORDER BY owner) AS shares
         FROM (SELECT k, owner, sum(bad) AS bad, sum(explained) AS explained, sum(extra) AS extra, sum(unknown) AS unknown FROM share JOIN look USING (trace_id) GROUP BY 1, 2) q GROUP BY 1),
patterns AS (
  SELECT q.*, sums.shares FROM (SELECT k, failed, slow, origins, slow_by, owners, count(*) AS n, (array_agg(trace_id ORDER BY trace_id))[1:{EXAMPLES}] AS examples, min(at) AS first, max(at) AS last, {sha % ('trace_id', 'trace_id')} AS sha FROM look GROUP BY 1, 2, 3, 4, 5, 6) q JOIN sums USING (k)
  ORDER BY n DESC, k LIMIT {MAX_PATTERNS + 1}),
calls AS (
  SELECT pservice AS caller, service AS target, win, true AS observed, count(*) AS n, count(*) FILTER (WHERE failed) AS failed, count(DISTINCT trace_id) AS requests, (array_agg(DISTINCT trace_id))[1:{EXAMPLES}] AS examples, {sha % ('id::text', 'id')} AS sha FROM z WHERE pservice <> service GROUP BY 1, 2, 3
  UNION ALL SELECT service, owner, win, false, count(*), count(*) FILTER (WHERE failed), count(DISTINCT trace_id), (array_agg(DISTINCT trace_id))[1:{EXAMPLES}], {sha % ('id::text', 'id')} FROM z WHERE owner <> service GROUP BY 1, 2, 3
  ORDER BY 5 DESC, 1, 2, 3 LIMIT {MAX_PATTERNS}),
-- a signal began with the first of three such steps within a minute; steps without a time of their own say nothing about who was first
began AS (
  SELECT owner, what, coalesce(min(ts) FILTER (WHERE third <= ts + interval '1 minute'), min(ts) FILTER (WHERE ts >= %(start)s)) AS at,
         coalesce({first % "third <= ts + interval '1 minute'"}, {first % 'ts >= %(start)s'}) AS id
  FROM (SELECT id, owner, what, ts, lead(ts, 2) OVER (PARTITION BY owner, what ORDER BY ts, id) AS third
        FROM (SELECT id, owner, ts, 'failed' AS what FROM z WHERE failed AND own_time AND ts >= %(lead)s UNION ALL SELECT id, owner, ts, 'slow' FROM z WHERE slow AND own_time AND ts >= %(lead)s) q) w GROUP BY 1, 2),
-- and it ended with the last of three such steps within a minute, or with the very last one. What came after each of the two is counted here; timeline.py decides
entries AS MATERIALIZED (SELECT id, owner, ts, failed, slow FROM z WHERE entry AND own_time AND ts >= %(lead)s),
trouble AS (SELECT id, owner, ts, 'failed' AS what FROM entries WHERE failed UNION ALL SELECT id, owner, ts, 'slow' FROM entries WHERE slow),
ends AS (
  SELECT DISTINCT owner, what, at FROM (
    SELECT owner, what, unnest(ARRAY[max(ts) FILTER (WHERE third >= ts - interval '1 minute'), max(ts)]) AS at
    FROM (SELECT owner, what, ts, lag(ts, 2) OVER (PARTITION BY owner, what ORDER BY ts, id) AS third FROM trouble) q GROUP BY 1, 2) w WHERE at IS NOT NULL),
ended AS (
  SELECT owner, what, at, {first % 'ts = at AND bad'} AS id, count(*) FILTER (WHERE ts > at) AS after, count(*) FILTER (WHERE ts > at AND NOT bad) AS good, min(ts) FILTER (WHERE ts > at AND NOT bad) AS next, {first % 'ts > at AND NOT bad'} AS next_id,
         max(ts) FILTER (WHERE ts > at AND NOT bad) AS seen
  FROM (SELECT e.*, i.id, i.ts, CASE e.what WHEN 'failed' THEN i.failed ELSE i.slow END AS bad FROM ends e JOIN entries i USING (owner) WHERE i.ts >= e.at) q GROUP BY 1, 2, 3)
SELECT (SELECT json_agg(json_build_array(owner, win, by_caller, total, failed, slow, unreachable, p95, coalesce(ids, '{{}}'), sha) ORDER BY owner, win, by_caller) FROM steps) AS steps,
       (SELECT json_agg(json_build_array(n, failed, slow, origins, slow_by, owners, shares, examples, first, last, sha) ORDER BY n DESC, k) FROM patterns) AS patterns,
       (SELECT json_agg(json_build_array(path, n, examples, sha) ORDER BY n DESC, path) FROM chains) AS chains,
       (SELECT json_agg(json_build_array(caller, target, win, observed, n, failed, requests, examples, sha) ORDER BY n DESC, caller, target, win) FROM calls) AS calls,
       (SELECT json_agg(json_build_array(owner, what, at, id) ORDER BY owner, what) FROM began WHERE at IS NOT NULL) AS began,
       (SELECT json_agg(json_build_array(owner, what, at, id, after, good, next, next_id, seen) ORDER BY owner, what, at) FROM ended) AS ended"""
