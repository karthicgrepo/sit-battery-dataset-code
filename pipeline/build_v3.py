"""Build the version 3 additions of the SIT battery degradation dataset from the
original tester and logger exports.

Outputs (under OUT):
  TimeSeries/<cell>_timeseries.csv.gz   one row per tester record, absolute timestamp
  Sessions/<cell>_sessions.csv          one row per test session, with quality flags
  Sessions/<cell>_events.csv            the tester event log (Repower cells)
  Temperature/<cell>_temperature.csv    all logger readings of the cell's sensors
  build_report.txt                      counts and checks

Inputs (RAW is the root of the original exports):
  Repower Data as up to 31 AUG 2023/C_renamed_channel_data/<channel>/*.xlsx  (+ Misplayed_recipe_data.zip)
  Chroma_export_deep_cycle_upto_31aug2023/B_channel_data/<cell>/Detail_*.xlsx
  micro_cycling_data_ch_5/, micro_cycling_data_ch_7/   (Detail_*.csv, reference tests in a sub-folder)
  Repower Data as up to 31 AUG 2023/Temperature_by_date/T*.xlsx  (40-channel logger, one file per test day)
V2 is the Data folder of the previous release (version 2); it is used only to mark which
sessions were part of its cycle files.

No measured value is changed. Numbers are written in the shortest form that reproduces the
value stored by the tester. Timestamps are local Singapore time (SGT, UTC+08:00), as recorded.

Usage: python build_v3.py RAW V2 OUT [--workers 14] [--only timeseries|temperature]
"""
import argparse, csv, glob, gzip, io, os, re, sys, zipfile
from datetime import datetime, timedelta
from collections import defaultdict
from multiprocessing import Pool

REPOWER_DIR = 'Repower Data as up to 31 AUG 2023/C_renamed_channel_data'
CHROMA_DIR = 'Chroma_export_deep_cycle_upto_31aug2023/B_channel_data'
G4_DIRS = {'101-5': 'micro_cycling_data_ch_5', '101-7': 'micro_cycling_data_ch_7'}
LOGGER_DIR = 'Repower Data as up to 31 AUG 2023/Temperature_by_date'

# Cells 001-1 and 001-2 exchanged Repower #001 channels 1 and 2 at the session starting
# 2023-01-04 12:29:29 (the version 2 cycle files of 001-1 continue from channel 2 on that day).
SWAP_START = '2023-01-04 12:29:29'

GROUP = {**{f'001-{i}': 'G1' for i in range(1, 9)}, '101-1': 'G1', '101-3': 'G1',
         **{f'002-{i}': 'G2' for i in range(1, 5)}, '002-5': 'G3', '002-7': 'G3',
         '003-1': 'G3', '003-3': 'G3', '003-5': 'G3', '003-7': 'G3', '101-5': 'G4', '101-7': 'G4'}

# logger channels of each cell; 001-1 and 001-2 change at the exchange (laboratory README)
def sensors(cell, ts):
    if cell in ('001-1', '001-2'):
        before = ts < SWAP_START
        if cell == '001-1':
            return ['T9'] if before else ['T10']
        return ['T10'] if before else ['T9']
    fixed = {'101-1': ['T1', 'T2'], '101-3': ['T3', 'T4'], '101-5': ['T5', 'T6'], '101-7': ['T7', 'T8'],
             '001-3': ['T11'], '001-4': ['T12'], '001-5': ['T13'], '001-6': ['T14'], '001-7': ['T15'],
             '001-8': ['T16'], '002-1': ['T17'], '002-2': ['T18'], '002-3': ['T19'], '002-4': ['T20'],
             '002-5': ['T21'], '002-7': ['T22'], '003-1': ['T23'], '003-3': ['T24'], '003-5': ['T25'],
             '003-7': ['T26']}
    return fixed[cell]

FAULT_EVENTS = ('E0061', 'TEMP_WRONG', 'forced to jump', 'RTL terminate')

# All temperature files keep the logger's own timestamps. (The Chroma temperature files of the
# earlier releases had been rebuilt from the cycle files, with timestamps taken as the session start
# plus the relative time; their readings equal the logger's readings 10 s later.)

ROW_RE = re.compile(r'<row\b[^>]*>(.*?)</row>', re.S)
CELL_RE = re.compile(r'<c r="([A-Z]+)\d+"([^>]*?)(?:/>|>(?:<f>[^<]*</f>)?(?:<v>([^<]*)</v>|<is><t[^>]*>([^<]*)</t></is>)?</c>)')
SI_RE = re.compile(r'<si>(.*?)</si>', re.S)
T_RE = re.compile(r'<t[^>]*>([^<]*)</t>')


def colidx(c):
    n = 0
    for ch in c:
        n = n * 26 + ord(ch) - 64
    return n - 1


def unxml(s):
    return s.replace('&lt;', '<').replace('&gt;', '>').replace('&quot;', '"').replace('&apos;', "'").replace('&amp;', '&')


def num(v):
    if v is None or v == '':
        return ''
    try:
        f = float(v)
    except ValueError:
        return v
    if f != f:
        return ''
    if f.is_integer() and abs(f) < 1e15:
        return str(int(f))
    return repr(f)


def read_sheets(z, want):
    """Return {sheet name: list of rows (list of values)} for the wanted sheets of an open xlsx."""
    ss = []
    if 'xl/sharedStrings.xml' in z.namelist():
        ss = [unxml(''.join(T_RE.findall(si))) for si in SI_RE.findall(z.read('xl/sharedStrings.xml').decode('utf8', 'ignore'))]
    wb = z.read('xl/workbook.xml').decode('utf8', 'ignore')
    rels = z.read('xl/_rels/workbook.xml.rels').decode('utf8', 'ignore')
    rid = {re.search(r'Id="([^"]+)"', a).group(1): re.search(r'Target="([^"]+)"', a).group(1)
           for a in re.findall(r'<Relationship\b([^>]*)/?>', rels)}
    out = {}
    for a in re.findall(r'<sheet\b([^>]*)/?>', wb):
        nm = unxml(re.search(r'name="([^"]+)"', a).group(1))
        if want is not None and nm not in want:
            continue
        p = 'xl/' + rid[re.search(r'r:id="([^"]+)"', a).group(1)].lstrip('/').replace('xl/', '')
        x = z.read(p).decode('utf8', 'ignore')
        rows = []
        for r in ROW_RE.findall(x):
            vals = {}
            for c, attr, v, isv in CELL_RE.findall(r):
                val = v if v != '' else isv
                if 't="s"' in attr and val != '':
                    val = ss[int(val)]
                vals[colidx(c)] = unxml(val) if isinstance(val, str) else val
            rows.append([vals.get(k, '') for k in range(max(vals) + 1)] if vals else [])
        out[nm] = rows
    return out


def stamp(s):
    """'2022_09_02_09_05_50' or '20220902090550' -> '2022-09-02 09:05:50'."""
    d = re.sub(r'\D', '', s)[:14]
    return f'{d[0:4]}-{d[4:6]}-{d[6:8]} {d[8:10]}:{d[10:12]}:{d[12:14]}'


# ------------------------------------------------------------------ Repower
REPOWER_COLS = [('cycle_id', 'Cycle ID'), ('step_id', 'Step ID'), ('record_id', 'Record ID'),
                ('step_type', 'Step State'), ('step_no', 'Work Step No'), ('step_time_s', 'Relative Time(Sec)'),
                ('voltage_V', 'Voltage(V)'), ('current_A', 'Current(A)'), ('capacity_Ah', 'Capacity(Ah)'),
                ('energy_Wh', 'Energy(Wh)'), ('charge_capacity_Ah', 'Charge Capacity(Ah)'),
                ('discharge_capacity_Ah', 'Discharge Capacity(Ah)'), ('charge_energy_Wh', 'Charge Energy(Wh)'),
                ('discharge_energy_Wh', 'Discharge Energy(Wh)'),
                ('global_charge_capacity_Ah', 'Global charge Capacity(Ah)'),
                ('global_discharge_capacity_Ah', 'Global discharge Capacity(Ah)'), ('power_W', 'POWER(W)')]
REPOWER_HEADER = ['timestamp_sgt', 'session_id', 'quality_flag'] + [a for a, _ in REPOWER_COLS]

CHROMA_COLS = [('cycle_id', 'Cycle'), ('loop', 'Loop'), ('step_id', 'Step'), ('step_no', 'Step No.'),
               ('step_type', 'Step Mode'), ('step_status', 'Status'), ('test_time_ms', 'DWell Time(ms)'),
               ('step_time_ms', 'Step DWell Time(ms)'), ('voltage_V', 'Voltage(V)'), ('current_A', 'Current(A)'),
               ('capacity_Ah', 'Capacity(Ah)'), ('total_capacity_Ah', 'Total Capacity(Ah)'),
               ('power_W', 'Power(W)'), ('energy_Wh', 'Wh'), ('sub_step_no', 'Sub Step No.'),
               ('sub_step_mode', 'Sub Step Mode')]
CHROMA_HEADER = ['timestamp_sgt', 'session_id', 'quality_flag'] + [a for a, _ in CHROMA_COLS]


def stream_rows(z, member, ss):
    """Yield the rows of a worksheet as {column index: value}, reading the XML in chunks."""
    import codecs
    dec = codecs.getincrementaldecoder('utf-8')(errors='ignore')
    buf = ''
    with z.open(member) as f:
        while True:
            chunk = f.read(1 << 22)
            buf += dec.decode(chunk, final=not chunk)
            end = buf.rfind('</row>')
            if end >= 0:
                part, buf = buf[:end + 6], buf[end + 6:]
                for r in ROW_RE.findall(part):
                    vals = {}
                    for c, attr, v, isv in CELL_RE.findall(r):
                        val = v if v != '' else isv
                        if 't="s"' in attr and val != '':
                            val = ss[int(val)]
                        vals[colidx(c)] = unxml(val)
                    yield vals
            if not chunk:
                break


def sheet_paths(z):
    wb = z.read('xl/workbook.xml').decode('utf8', 'ignore')
    rels = z.read('xl/_rels/workbook.xml.rels').decode('utf8', 'ignore')
    rid = {re.search(r'Id="([^"]+)"', a).group(1): re.search(r'Target="([^"]+)"', a).group(1)
           for a in re.findall(r'<Relationship\b([^>]*)/?>', rels)}
    out = {}
    for a in re.findall(r'<sheet\b([^>]*)/?>', wb):
        nm = unxml(re.search(r'name="([^"]+)"', a).group(1))
        out[nm] = 'xl/' + rid[re.search(r'r:id="([^"]+)"', a).group(1)].lstrip('/').replace('xl/', '')
    return out


def shared_strings(z):
    if 'xl/sharedStrings.xml' not in z.namelist():
        return []
    return [unxml(''.join(T_RE.findall(si))) for si in SI_RE.findall(z.read('xl/sharedStrings.xml').decode('utf8', 'ignore'))]


def tmp_path(tmp, cell, sid):
    return os.path.join(tmp, f'{cell}__{sid}.csv.gz')


def repower_job(t):
    """t = (cell, session_id, path, member, flags, tmpdir). Streams the Record Layer to a gzip file."""
    cell, sid, path, member, flags, tmp = t
    out = tmp_path(tmp, cell, sid)
    try:
        if member:
            with zipfile.ZipFile(path) as outer:
                z = zipfile.ZipFile(io.BytesIO(outer.read(member)))
        else:
            z = zipfile.ZipFile(path)
        sp = sheet_paths(z)
        small = read_sheets(z, {'Template Info', 'Event'})
        ti = [str(r[0]) for r in small.get('Template Info', []) if r and r[0]]
        template = next((x.split(':', 1)[1].strip() for x in ti if x.startswith('Call template')), '')
        events = []
        for r in small.get('Event', [])[1:]:
            r = list(r) + ['', '', '']
            desc = str(r[1]).strip()
            if desc:
                events.append(dict(cell=cell, session_id=sid, event_no=num(r[0]), description=desc, time_sgt=str(r[2]).strip()))
        if any(any(k in e['description'] for k in FAULT_EVENTS) for e in events):
            flags = sorted(set(flags) | {'tester_event'})
        flag = ';'.join(flags)
        if 'Record Layer' not in sp:
            return dict(cell=cell, session_id=sid, error='no Record Layer'), '', events
        ss = shared_strings(z)
        rows = stream_rows(z, sp['Record Layer'], ss)
        hv = next(rows)
        head = [str(hv.get(k, '')).strip() for k in range(max(hv) + 1)]
        idx = {h: i for i, h in enumerate(head)}
        ts_i = idx.get('System Time')
        cols = [(name, idx.get(h)) for name, h in REPOWER_COLS]
        n = 0; first = last = ''
        with gzip.open(out, 'wt', encoding='utf8', newline='', compresslevel=6) as g:
            w = csv.writer(g, lineterminator=chr(10))
            for r in rows:
                c0 = str(r.get(0, ''))
                if not re.fullmatch(r'\s*\d+(\.0+)?\s*', c0):
                    continue  # cycle and step summary lines inside the Record Layer
                ts = str(r.get(ts_i, '')).strip() if ts_i is not None else ''
                rec = [ts, sid, flag]
                for name, i in cols:
                    v = r.get(i, '') if i is not None else ''
                    rec.append(str(v).strip() if name == 'step_type' else num(v))
                w.writerow(rec)
                n += 1
                if not first:
                    first = ts
                last = ts
    except Exception as e:  # noqa: BLE001
        return dict(cell=cell, session_id=sid, error=repr(e)), '', []
    info = dict(cell=cell, session_id=sid, source=os.path.basename(path) + (f'!{member}' if member else ''),
                template=template, start_sgt=first, end_sgt=last, n_rows=n, quality_flag=flag, error='')
    return info, out, events


def chroma_values(idx, r):
    vals = []
    for name, h in CHROMA_COLS:
        i = idx.get(h)
        v = r.get(i, '') if isinstance(r, dict) else (r[i] if i is not None and i < len(r) else '')
        if i is None:
            v = ''
        vals.append(str(v).strip() if name in ('step_type', 'step_status', 'sub_step_mode') else num(v))
    return vals


ISO_TS = re.compile(r'\d{4}-\d\d-\d\d \d\d:\d\d:\d\d$')


def chroma_ts(raw, start, dwell):
    """TEST TIME as recorded when it is a full date and time; otherwise (a few files store it
    without seconds, day first) the session start from the file name plus the elapsed test time."""
    ts = str(raw).strip().replace('/', '-')
    if ISO_TS.match(ts):
        return ts, False
    try:
        ms = float(dwell)
    except (TypeError, ValueError):
        return '', True
    return (start + timedelta(milliseconds=ms)).strftime('%Y-%m-%d %H:%M:%S'), True


def chroma_job(t):
    """Chroma deep-cycling Detail_*.xlsx (101-1, 101-3) or micro-cycling Detail_*.csv (101-5, 101-7)."""
    cell, sid, path, member, flags, tmp = t
    out = tmp_path(tmp, cell, sid)
    flag = ';'.join(flags)
    template = ''
    n = 0; first = last = ''
    start = datetime.strptime(re.sub(r'\D', '', sid)[:14], '%Y%m%d%H%M%S')
    derived = 0
    try:
        with gzip.open(out, 'wt', encoding='utf8', newline='', compresslevel=6) as g:
            w = csv.writer(g, lineterminator=chr(10))
            if path.endswith('.csv'):
                with open(path, encoding='utf-8-sig', errors='replace', newline='') as f:
                    rd = csv.reader(f)
                    for l in rd:
                        if l and l[0].startswith('Recipe Name'):
                            template = l[0].split(':', 1)[1].strip()
                        if l and l[0].strip() == 'Description':
                            idx = {h.strip(): i for i, h in enumerate(l)}
                            break
                    ts_i = idx.get('TEST TIME'); dw_i = idx.get('DWell Time(ms)')
                    for l in rd:
                        if not l or ts_i is None or ts_i >= len(l) or not l[ts_i].strip():
                            continue
                        ts, d = chroma_ts(l[ts_i], start, l[dw_i] if dw_i is not None and dw_i < len(l) else '')
                        derived += d
                        if not ts:
                            continue
                        w.writerow([ts, sid, flag] + chroma_values(idx, l))
                        n += 1
                        if not first:
                            first = ts
                        last = ts
            else:
                z = zipfile.ZipFile(path)
                sp = sheet_paths(z)
                rows = stream_rows(z, next(iter(sp.values())), shared_strings(z))
                hv = next(rows)
                idx = {str(hv.get(k, '')).strip(): k for k in range(max(hv) + 1)}
                ts_i = idx.get('TEST TIME'); dw_i = idx.get('DWell Time(ms)')
                for r in rows:
                    raw = str(r.get(ts_i, '')).strip() if ts_i is not None else ''
                    if not raw:
                        continue
                    ts, d = chroma_ts(raw, start, r.get(dw_i, '') if dw_i is not None else '')
                    derived += d
                    if not ts:
                        continue
                    w.writerow([ts, sid, flag] + chroma_values(idx, r))
                    n += 1
                    if not first:
                        first = ts
                    last = ts
    except Exception as e:  # noqa: BLE001
        return dict(cell=cell, session_id=sid, error=repr(e)), '', []
    info = dict(cell=cell, session_id=sid, source=os.path.relpath(path, os.path.dirname(os.path.dirname(path))),
                template=template, start_sgt=first, end_sgt=last, n_rows=n, quality_flag=flag, error='',
                derived_timestamps=derived)
    return info, out, []


def ts_job(t):
    return repower_job(t) if t[0][:3] in ('001', '002', '003') else chroma_job(t)


def v2_sessions(v2):
    """Session start stamps present in the version 2 cycle files, per physical cell."""
    keep = defaultdict(set)
    for f in glob.glob(os.path.join(v2, 'Cycle_Summary', '*.csv')):
        cell = os.path.basename(f)[:-4]
        with open(f, newline='') as fh:
            for r in csv.DictReader(fh):
                keep[cell].add(stamp(r['Filename'][:19]))
    for cell, ch in (('101-5', 'Channel_5'), ('101-7', 'Channel_7')):
        for p in glob.glob(os.path.join(v2, 'Chroma_101', 'Micro_Cycling', ch, '**', 'Detail_*.csv'), recursive=True):
            keep[cell].add(stamp(os.path.basename(p)[7:21]))
    return keep


def tasks(raw, v2keep):
    rep, chro = [], []
    base = os.path.join(raw, REPOWER_DIR)
    for ch in sorted(os.listdir(base)):
        d = os.path.join(base, ch)
        if not os.path.isdir(d):
            continue
        for f in sorted(os.listdir(d)):
            p = os.path.join(d, f)
            if f.endswith('.xlsx'):
                st = stamp(f[:19])
                cell = ch
                if ch in ('001-1', '001-2') and st >= SWAP_START:
                    cell = '001-2' if ch == '001-1' else '001-1'
                flags = [] if st in v2keep[cell] else ['not_in_v2']
                rep.append((cell, f[:-5], p, None, flags, st))
            elif f.lower().endswith('.zip'):
                with zipfile.ZipFile(p) as z:
                    for m in sorted(z.namelist()):
                        if m.lower().endswith('.xlsx'):
                            bn = os.path.basename(m)
                            st = stamp(bn[:19]) if re.match(r'\d{4}_\d\d_\d\d_\d\d_\d\d_\d\d', bn) else '9999'
                            rep.append((ch, bn[:-5], p, m, ['not_in_v2', 'protocol_deviation_1C'], st))
    for cell in ('101-1', '101-3'):
        d = os.path.join(raw, CHROMA_DIR, cell)
        for f in sorted(os.listdir(d)):
            if f.endswith('.xlsx'):
                st = stamp(f[7:21])
                chro.append((cell, f[:-5], os.path.join(d, f), None, [] if st in v2keep[cell] else ['not_in_v2'], st))
    for cell, sub in G4_DIRS.items():
        for p in sorted(glob.glob(os.path.join(raw, sub, '**', 'Detail_*.csv'), recursive=True)):
            f = os.path.basename(p)
            st = stamp(f[7:21])
            flags = [] if st in v2keep[cell] else ['not_in_v2']
            if os.path.dirname(p) != os.path.join(raw, sub):
                flags.append('reference_test')
            chro.append((cell, f[:-4], p, None, flags, st))
    return rep, chro


def finish_cell(out, cell, rows, events):
    """Write the session table and event log of one cell, then mark the cell as complete."""
    rows.sort(key=lambda r: r['start_sgt'] or '9999')
    prev = None
    for r in rows:
        r['gap_before_h'] = ''
        if prev and r['start_sgt']:
            a = datetime.strptime(prev[:19], '%Y-%m-%d %H:%M:%S')
            b = datetime.strptime(r['start_sgt'][:19], '%Y-%m-%d %H:%M:%S')
            r['gap_before_h'] = f'{(b - a).total_seconds() / 3600:.2f}'
        prev = r['end_sgt'] or prev
        r['group'] = GROUP[cell]
    cols = ['cell', 'group', 'session_id', 'source', 'template', 'start_sgt', 'end_sgt', 'gap_before_h', 'n_rows', 'quality_flag']
    with open(os.path.join(out, 'Sessions', f'{cell}_sessions.csv'), 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction='ignore', lineterminator=chr(10))
        w.writeheader(); w.writerows(rows)
    if events:
        with open(os.path.join(out, 'Sessions', f'{cell}_events.csv'), 'w', newline='') as f:
            w = csv.DictWriter(f, fieldnames=['cell', 'session_id', 'event_no', 'description', 'time_sgt'], lineterminator=chr(10))
            w.writeheader(); w.writerows(events)
    nflag = defaultdict(int)
    for r in rows:
        for x in (r['quality_flag'] or 'none').split(';'):
            nflag[x] += 1
    line = (f"{cell}: {len(rows)} sessions, {sum(int(r['n_rows']) for r in rows)} rows, "
            f"{rows[0]['start_sgt']} to {max(r['end_sgt'] for r in rows)}, flags {dict(nflag)}, "
            f"sessions with timestamps from start + elapsed time: {sum(1 for r in rows if r.get('derived_timestamps'))}")
    with open(os.path.join(out, 'TimeSeries', f'{cell}.done'), 'w') as f:
        f.write(line + chr(10))
    return line


def build_timeseries(raw, v2, out, workers, report):
    keep = v2_sessions(v2)
    rep, chro = tasks(raw, keep)
    alltasks = sorted(rep, key=lambda t: (t[0], t[5])) + sorted(chro, key=lambda t: (t[0], t[5]))
    report.append(f'sessions to process: Repower {len(rep)}, Chroma {len(chro)}')
    for d in ('TimeSeries', 'Sessions'):
        os.makedirs(os.path.join(out, d), exist_ok=True)
    tmp = os.path.join(out, '_tmp_sessions')
    os.makedirs(tmp, exist_ok=True)
    done = {f[:-5] for f in os.listdir(os.path.join(out, 'TimeSeries')) if f.endswith('.done')}
    jobs = [(t[0], t[1], t[2], t[3], t[4], tmp) for t in alltasks if t[0] not in done]
    for c in sorted(done):
        report.append(open(os.path.join(out, 'TimeSeries', f'{c}.done')).read().strip() + ' (from an earlier run)')
    sess, evs, errors = [], [], []
    cur = None; fh = None
    with Pool(workers) as pool:
        for j, (info, chunk, events) in zip(jobs, pool.imap(ts_job, jobs, chunksize=1)):
            cell = j[0]
            if cell != cur:
                if fh:
                    fh.close()
                    report.append(finish_cell(out, cur, sess, evs))
                    print(report[-1], flush=True)
                cur = cell; sess, evs = [], []
                fh = open(os.path.join(out, 'TimeSeries', f'{cell}_timeseries.csv.gz'), 'wb')
                hdr = REPOWER_HEADER if cell[:3] in ('001', '002', '003') else CHROMA_HEADER
                fh.write(gzip.compress((','.join(hdr) + chr(10)).encode('utf8')))
                print('writing', cell, flush=True)
            if info.get('error'):
                errors.append(f"{cell} {info['session_id']}: {info['error']}")
                continue
            with open(chunk, 'rb') as part:  # each session is a complete gzip member
                while True:
                    blk = part.read(1 << 24)
                    if not blk:
                        break
                    fh.write(blk)
            os.remove(chunk)
            sess.append(info)
            evs.extend(events)
    if fh:
        fh.close()
        report.append(finish_cell(out, cur, sess, evs))
    report.append(f'errors: {len(errors)}')
    report.extend(errors)


# ------------------------------------------------------------------ temperature
def logger_job(path):
    try:
        sh = read_sheets(zipfile.ZipFile(path), None)
    except Exception as e:  # noqa: BLE001
        return path, None, repr(e)
    rows = next(iter(sh.values()))
    head = [str(h).strip() for h in rows[0]]
    idx = {h.replace('MTV ', ''): i for i, h in enumerate(head)}
    ti = idx.get('System Time')
    out = defaultdict(list)
    for r in rows[1:]:
        if not r or ti is None or ti >= len(r) or not str(r[ti]).strip():
            continue
        ts = stamp(str(r[ti]).strip())
        for cell in GROUP:
            vals = []
            for s in sensors(cell, ts):
                i = idx.get(s)
                vals.append(num(r[i]) if i is not None and i < len(r) else '')
            if any(v != '' for v in vals):
                out[cell].append([ts] + vals)
    return path, dict(out), None


def temp_header(cell):
    s = sensors(cell, '2022-01-01 00:00:00')
    return ['datetime'] + ([f'temperature_{x}_C' for x in s] if len(s) == 2 else ['temperature_C'])


def compare_v2(new_path, old_path):
    """Merge-join two timestamp-sorted CSVs; count identical, different and missing rows."""
    same = diff = missing = 0
    with open(new_path, newline='') as fn, open(old_path, newline='') as fo:
        rn, ro = csv.reader(fn), csv.reader(fo)
        next(rn); next(ro)
        a = next(rn, None)
        for b in ro:
            while a is not None and a[0] < b[0]:
                a = next(rn, None)
            if a is None or a[0] != b[0]:
                missing += 1
            elif [num(x) if x not in ('None', '') else '' for x in b[1:]] == a[1:]:
                same += 1
            else:
                diff += 1
    return same, diff, missing


def test_periods(raw, v2):
    """First and last test day of each cell, from its session start times. A logger channel
    is attributed to a cell only within this period (outside it the sensor was not on test)."""
    rep, chro = tasks(raw, v2_sessions(v2))
    per = {}
    for t in rep + chro:
        if t[5][:4] == '9999':
            continue
        a, b = per.get(t[0], (t[5][:10], t[5][:10]))
        per[t[0]] = (min(a, t[5][:10]), max(b, t[5][:10]))
    return per


def build_temperature(raw, v2, out, workers, report):
    files = sorted(glob.glob(os.path.join(raw, LOGGER_DIR, 'T*.xlsx')))
    report.append(f'logger day files: {len(files)}')
    period = test_periods(raw, v2)
    report.append('test periods (temperature kept only within): ' + ', '.join(f'{c} {a} to {b}' for c, (a, b) in sorted(period.items())))
    os.makedirs(os.path.join(out, 'Temperature'), exist_ok=True)
    fhs, wrs, last, count, days, span = {}, {}, {}, defaultdict(int), defaultdict(set), {}
    for cell in sorted(GROUP):
        fhs[cell] = open(os.path.join(out, 'Temperature', f'{cell}_temperature.csv'), 'w', newline='')
        wrs[cell] = csv.writer(fhs[cell], lineterminator=chr(10))
        wrs[cell].writerow(temp_header(cell))
        last[cell] = ''
    errors = []
    with Pool(workers) as pool:
        for path, d, err in pool.imap(logger_job, files, chunksize=1):
            if err:
                errors.append(f'{os.path.basename(path)}: {err}'); continue
            for cell, rows in d.items():
                rows.sort(key=lambda r: r[0])
                lo, hi = period.get(cell, ('9999', '0000'))
                for r in rows:
                    if not (lo <= r[0][:10] <= hi):
                        continue  # sensor channel outside the cell's test period
                    if r[0] <= last[cell]:
                        continue  # duplicate or out-of-order timestamp
                    wrs[cell].writerow(r); last[cell] = r[0]; count[cell] += 1; days[cell].add(r[0][:10])
                    span.setdefault(cell, r[0])
    for cell in sorted(GROUP):
        fhs[cell].close()
        msg = f"{cell}: {count[cell]} readings, {span.get(cell, '')[:10]} to {last[cell][:10]}, {len(days[cell])} days"
        old = glob.glob(os.path.join(v2, '*', 'Temperature', f'{cell}_temperature.csv'))
        if old:
            same, diff, missing = compare_v2(os.path.join(out, 'Temperature', f'{cell}_temperature.csv'), old[0])
            msg += f' | v2 rows: identical {same}, different {diff}, absent from rebuild {missing}'
        report.append(msg)
    report.append(f'logger errors: {len(errors)}'); report.extend(errors)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('raw'); ap.add_argument('v2'); ap.add_argument('out')
    ap.add_argument('--workers', type=int, default=max(1, (os.cpu_count() or 2) - 2))
    ap.add_argument('--only', choices=['timeseries', 'temperature'])
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    report = []
    if a.only in (None, 'temperature'):
        build_temperature(a.raw, a.v2, a.out, a.workers, report)
    if a.only in (None, 'timeseries'):
        build_timeseries(a.raw, a.v2, a.out, a.workers, report)
    name = 'build_report.txt' if a.only is None else f'build_report_{a.only}.txt'
    with open(os.path.join(a.out, name), 'w') as f:
        f.write('\n'.join(report) + '\n')
    print('\n'.join(report))


if __name__ == '__main__':
    main()
