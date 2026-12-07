"""Write the documentation files of the version 3 release from the build outputs.

Usage: python make_docs.py BUILD ROOM_ESTIMATE_CSV
  BUILD               output folder of build_v3.py (TimeSeries/, Sessions/, Temperature/)
  ROOM_ESTIMATE_CSV   daily start-of-day temperature estimate (columns day, first_med, nch)
Writes BUILD/Documentation/*, BUILD/Sessions/README.md, BUILD/TimeSeries/README.md,
BUILD/Temperature_README/<tester>.md and BUILD/stats.json (numbers quoted in the paper).
"""
import csv, json, os, statistics as st, sys
from collections import Counter, defaultdict

BUILD, ROOM = sys.argv[1], sys.argv[2]
DOC = os.path.join(BUILD, 'Documentation')
os.makedirs(DOC, exist_ok=True)
NL = chr(10)

CELLS = {  # cell: (group, tester, channels, sensors, folder name in Data/)
    '001-1': ('G1', 'Repower #001', '1', 'T9', 'Repower_001'), '001-2': ('G1', 'Repower #001', '2', 'T10', 'Repower_001'),
    '001-3': ('G1', 'Repower #001', '3', 'T11', 'Repower_001'), '001-4': ('G1', 'Repower #001', '4', 'T12', 'Repower_001'),
    '001-5': ('G1', 'Repower #001', '5', 'T13', 'Repower_001'), '001-6': ('G1', 'Repower #001', '6', 'T14', 'Repower_001'),
    '001-7': ('G1', 'Repower #001', '7', 'T15', 'Repower_001'), '001-8': ('G1', 'Repower #001', '8', 'T16', 'Repower_001'),
    '002-1': ('G2', 'Repower #002', '1', 'T17', 'Repower_002'), '002-2': ('G2', 'Repower #002', '2', 'T18', 'Repower_002'),
    '002-3': ('G2', 'Repower #002', '3', 'T19', 'Repower_002'), '002-4': ('G2', 'Repower #002', '4', 'T20', 'Repower_002'),
    '002-5': ('G3', 'Repower #002', '5+6', 'T21', 'Repower_002'), '002-7': ('G3', 'Repower #002', '7+8', 'T22', 'Repower_002'),
    '003-1': ('G3', 'Repower #003', '1+2', 'T23', 'Repower_003'), '003-3': ('G3', 'Repower #003', '3+4', 'T24', 'Repower_003'),
    '003-5': ('G3', 'Repower #003', '5+6', 'T25', 'Repower_003'), '003-7': ('G3', 'Repower #003', '7+8', 'T26', 'Repower_003'),
    '101-1': ('G1', 'Chroma #101', '1+2', 'T1;T2', 'Chroma_101'), '101-3': ('G1', 'Chroma #101', '3+4', 'T3;T4', 'Chroma_101'),
    '101-5': ('G4', 'Chroma #101', '5+6', 'T5;T6', 'Chroma_101'), '101-7': ('G4', 'Chroma #101', '7+8', 'T7;T8', 'Chroma_101'),
}
SWAP = '2023-01-04 12:29:29'

# ---------------------------------------------------------------- sessions and flags
sess = {}
for c in CELLS:
    with open(os.path.join(BUILD, 'Sessions', f'{c}_sessions.csv'), newline='') as f:
        sess[c] = list(csv.DictReader(f))
flag_sessions = Counter(); flag_cells = defaultdict(set); rows_total = 0; sess_total = 0
per_cell = {}
for c, rows in sess.items():
    n = sum(int(r['n_rows']) for r in rows); rows_total += n; sess_total += len(rows)
    fl = Counter()
    for r in rows:
        for x in filter(None, r['quality_flag'].split(';')):
            fl[x] += 1; flag_sessions[x] += 1; flag_cells[x].add(c)
    per_cell[c] = dict(sessions=len(rows), rows=n, first=min(r['start_sgt'] for r in rows if r['start_sgt']),
                       last=max(r['end_sgt'] for r in rows if r['end_sgt']), flags=dict(fl))
events = {c: sum(1 for _ in open(os.path.join(BUILD, 'Sessions', f'{c}_events.csv'))) - 1
          for c in CELLS if os.path.exists(os.path.join(BUILD, 'Sessions', f'{c}_events.csv'))}

# ---------------------------------------------------------------- cell and channel map
with open(os.path.join(DOC, 'Cell_Channel_Map.csv'), 'w', newline='') as f:
    w = csv.writer(f, lineterminator=NL)
    w.writerow(['cell', 'group', 'tester', 'tester_channels', 'thermocouple_channels', 'valid_from_sgt', 'valid_to_sgt', 'notes'])
    for c, (g, t, ch, s, _) in CELLS.items():
        a, b = per_cell[c]['first'], per_cell[c]['last']
        if c == '001-1':
            w.writerow([c, g, t, '1', 'T9', a, SWAP, 'cells 001-1 and 001-2 exchanged tester channels and thermocouple channels at the session starting 2023-01-04 12:29:29'])
            w.writerow([c, g, t, '2', 'T10', SWAP, b, 'after the exchange'])
        elif c == '001-2':
            w.writerow([c, g, t, '2', 'T10', a, SWAP, 'cells 001-1 and 001-2 exchanged tester channels and thermocouple channels at the session starting 2023-01-04 12:29:29'])
            w.writerow([c, g, t, '1', 'T9', SWAP, b, 'after the exchange; the sessions from 4 January to 19 April 2023 hold mostly incomplete cycles and are flagged not_in_v2'])
        else:
            note = 'paired channels: one cell, recorded by the tester as one channel at the full current' if '+' in ch else ''
            if c == '002-5':
                note = (note + '; ' if note else '') + 'thermocouple T21 reads high and responds weakly to current (see Quality_Flags.md)'
            if c in ('101-5', '101-7'):
                note = 'micro-cycled cell; released folder ' + ('Channel_5' if c == '101-5' else 'Channel_7') + '; ' + note
            w.writerow([c, g, t, ch, s, a, b, note])

# ---------------------------------------------------------------- room-temperature estimate
room = list(csv.DictReader(open(ROOM, newline='')))
with open(os.path.join(DOC, 'room_temperature_estimate.csv'), 'w', newline='') as f:
    w = csv.writer(f, lineterminator=NL)
    w.writerow(['date', 'room_temperature_estimate_C', 'n_sensors'])
    for r in room:
        w.writerow([r['day'], r['first_med'], r['nch']])

# ---------------------------------------------------------------- T21 offset from the rebuilt temperature files
chamber = [c for c in CELLS if c[:3] in ('002', '003')]
first = {}
for c in chamber:
    with open(os.path.join(BUILD, 'Temperature', f'{c}_temperature.csv'), newline='') as f:
        rd = csv.reader(f); next(rd)
        for r in rd:
            if r[1] != '' and (c, r[0][:10]) not in first:
                first[(c, r[0][:10])] = (r[0][:16], float(r[1]))
offs = []
for (c, d), (t, v) in first.items():
    if c != '002-5':
        continue
    others = [first[(o, d)][1] for o in chamber if o != '002-5' and (o, d) in first and first[(o, d)][0] == t]
    if len(others) >= 5:
        offs.append(v - st.median(others))
t21 = dict(days=len(offs), median=round(st.median(offs), 2) if offs else None,
           q1=round(st.quantiles(offs, n=4)[0], 2) if len(offs) > 3 else None,
           q3=round(st.quantiles(offs, n=4)[2], 2) if len(offs) > 3 else None)

temp = {}
for c in CELLS:
    p = os.path.join(BUILD, 'Temperature', f'{c}_temperature.csv')
    days = set(); n = 0
    with open(p) as f:
        next(f)
        for l in f:
            days.add(l[:10]); n += 1
    temp[c] = dict(readings=n, days=len(days), first=min(days), last=max(days))

# ---------------------------------------------------------------- Quality_Flags.md
def span(cell, flag):
    d = [r['start_sgt'][:10] for r in sess[cell] if flag in r['quality_flag'] and r['start_sgt']]
    return (len(d), min(d), max(d)) if d else (0, '', '')


n5, a5, b5 = span('001-5', 'not_in_v2')
n2, a2, b2 = span('001-2', 'not_in_v2')
dev = [r['start_sgt'][:10] for c in CELLS for r in sess[c] if 'protocol_deviation_1C' in r['quality_flag'] and r['start_sgt']]
fl_desc = {
    'not_in_v2': f'The session is not part of the per-cycle files and cycle summaries of the earlier versions (the curated cycle-level dataset). This covers {n5} sessions of cell 001-5 ({a5} to {b5}), {n2} sessions of cell 001-2 after the channel exchange ({a2} to {b2}, mostly incomplete cycles), the G3 sessions run with the 1C recipe and a few Chroma sessions.',
    'protocol_deviation_1C': f'G3 session run by mistake with the 1C (50 A) recipe instead of the 2C recipe ({min(dev)} to {max(dev)}). These sessions were archived by the laboratory and are released here for completeness.',
    'tester_event': 'The tester event log of the session records a power or communication interruption that the tester resumed automatically ("Auto continue test (E0061)"), a temperature-channel alarm ("MTV(TEMP_WRONG)"), a forced step jump or an "RTL terminate" event. Repower cells only.',
    'reference_test': 'Full capacity test (or stepwise test) of a micro-cycled cell, stored in the measurements sub-folder of its micro-cycling channel.',
}
L = ['# Quality flags', '',
     'Every row of the time series (`TimeSeries/<cell>_timeseries.csv.gz`) and every row of the session tables (`Sessions/<cell>_sessions.csv`) carries a `quality_flag` field. Flags are set per session. An empty flag means that the session is part of the curated cycle-level files and that no tester fault event was recorded in it. Several flags are separated by `;`.',
     '', '| Flag | Meaning | Sessions | Cells |', '|---|---|---:|---|']
for k in ('not_in_v2', 'protocol_deviation_1C', 'tester_event', 'reference_test'):
    L.append(f'| `{k}` | {fl_desc[k]} | {flag_sessions.get(k, 0)} | {", ".join(sorted(flag_cells.get(k, [])))} |')
L += ['', '## Complete records and curated dataset', '',
      '* **Complete standardised records:** `TimeSeries/`, `Sessions/`. Every session found in the original exports, including the flagged ones.',
      '* **Curated cycle-level dataset:** the per-cycle files (`<tester>/Cycle_Data/`) and the cycle summaries (`Cycle_Summary/`), unchanged from version 2. All capacity and cycle statistics in the Data Descriptor are computed from these files. To reproduce them from the time series, keep the sessions whose flag does not contain `not_in_v2`.',
      '', '## Sensor-level notes', '',
      f'* **T21 (cell 002-5).** At the start of the test day, when the chamber cells are close to thermal equilibrium, T21 reads a median of {t21["median"]} °C (interquartile range {t21["q1"]} to {t21["q3"]} °C, {t21["days"]} days) above the median of the other chamber-cell sensors, and it responds weakly to cycling current. Treat its absolute values and its heating response with caution.',
      '* The thermocouple position on the cell surface, the attachment method, the sensor type and any calibration were not recorded.',
      '', '## Cells with accelerated capacity fade', '',
      'Cells 001-3, 001-8, 101-3, 003-1 and 003-5 ended below 50 % of their initial capacity and were taken off test before 31 August 2023. They are not flagged in the files; the Data Descriptor describes them, and users should decide explicitly how to treat them.', '']
open(os.path.join(DOC, 'Quality_Flags.md'), 'w', encoding='utf8').write(NL.join(L))

# ---------------------------------------------------------------- TimeSeries_and_Sessions.md
T = ['# Time series, session tables and event logs', '',
     'Version 3 adds, for each of the 22 cells, a time series with one row per tester record (`TimeSeries/<cell>_timeseries.csv.gz`, gzip-compressed CSV), a session table (`Sessions/<cell>_sessions.csv`) and, for the 18 Repower cells, the tester event log (`Sessions/<cell>_events.csv`). They are built from the original exports by `pipeline/build_v3.py` in the companion code. No measured value is changed; numbers are written in the shortest form that reproduces the value stored by the tester.', '',
     '**Time zone.** All timestamps are local Singapore time (SGT, UTC+08:00, no daylight saving), as recorded by the tester or logger PC. Repower timestamps have 1 s resolution; Chroma timestamps are given to the second, and `test_time_ms` gives the elapsed test time in milliseconds (the micro-cycling files are recorded every 0.1 s). Two sessions of cell 101-1 store the test time without seconds; for them the timestamp is the session start (from the file name) plus the elapsed test time. The clocks of the tester PCs and of the thermocouple logger were not documented as synchronised.', '',
     '**Sign convention.** Current is negative during discharge and positive during charge, as recorded. The direction of each step is also given by `step_type`.', '',
     '**Physical cells.** Every file follows the physical cell. Cells 001-1 and 001-2 exchanged Repower #001 channels (and thermocouple channels) at the session starting 2023-01-04 12:29:29; see `Cell_Channel_Map.csv`.', '',
     '## Repower cells (001-x, 002-x, 003-x)', '',
     '| Column | Original tester column | Description |', '|---|---|---|',
     '| `timestamp_sgt` | System Time | Absolute time of the record (SGT) |',
     '| `session_id` | (file name) | Session identifier: name of the original session workbook |',
     '| `quality_flag` | | Session quality flag (see `Quality_Flags.md`) |',
     '| `cycle_id` | Cycle ID | Cycle number within the session, as counted by the tester |',
     '| `step_id` | Step ID | Step number within the session |',
     '| `record_id` | Record ID | Record number within the session |',
     '| `step_type` | Step State | `CC Discharge`, `CC Charge`, `CV Charge`, `Still` (rest), ... |',
     '| `step_no` | Work Step No | Step of the test recipe |',
     '| `step_time_s` | Relative Time(Sec) | Time since the start of the step (s) |',
     '| `voltage_V` | Voltage(V) | Terminal voltage (V) |',
     '| `current_A` | Current(A) | Current (A), negative in discharge |',
     '| `capacity_Ah`, `energy_Wh` | Capacity(Ah), Energy(Wh) | Capacity and energy accumulated in the step |',
     '| `charge_capacity_Ah`, `discharge_capacity_Ah`, `charge_energy_Wh`, `discharge_energy_Wh` | Charge/Discharge Capacity(Ah), Charge/Discharge Energy(Wh) | As recorded by the tester |',
     '| `global_charge_capacity_Ah`, `global_discharge_capacity_Ah` | Global charge/discharge Capacity(Ah) | Tester counters, as recorded |',
     '| `power_W` | POWER(W) | Power (W) |', '',
     'The Repower tester also records on any change of 100 mV or 100 mA, so some rows are less than 1 s apart; the early sessions of March 2022 were recorded every 0.1 s.', '',
     '## Chroma cells (101-1, 101-3 deep cycling; 101-5, 101-7 micro-cycling)', '',
     '| Column | Original tester column | Description |', '|---|---|---|',
     '| `timestamp_sgt` | TEST TIME | Absolute time of the record (SGT), to the second |',
     '| `session_id` | (file name) | Session identifier: name of the original Detail file |',
     '| `quality_flag` | | Session quality flag |',
     '| `cycle_id`, `loop` | Cycle, Loop | Cycle and loop counters of the recipe |',
     '| `step_id`, `step_no` | Step, Step No. | Step counters |',
     '| `step_type` | Step Mode | `REST`, `CC Charge`, `CCCV Charge`, `CC Discharge`, ... |',
     '| `step_status` | Status | Step status, e.g. `StepRunning`, `StepFinishByCut_T` |',
     '| `test_time_ms`, `step_time_ms` | DWell Time(ms), Step DWell Time(ms) | Elapsed time since the start of the session and of the step (ms) |',
     '| `voltage_V`, `current_A` | Voltage(V), Current(A) | Terminal voltage (V) and current (A), negative in discharge |',
     '| `capacity_Ah`, `total_capacity_Ah` | Capacity(Ah), Total Capacity(Ah) | Step and running capacity (Ah) |',
     '| `power_W`, `energy_Wh` | Power(W), Wh | Power (W) and energy (Wh) |',
     '| `sub_step_no`, `sub_step_mode` | Sub Step No., Sub Step Mode | Sub-steps of the micro-cycling recipe (empty for deep cycling) |', '',
     '## Session tables', '',
     '| Column | Description |', '|---|---|',
     '| `cell`, `group` | Cell and test group |', '| `session_id` | Session identifier (as in the time series) |',
     '| `source` | Original file (and archive member, for archived sessions) |', '| `template` | Test recipe recorded by the tester |',
     '| `start_sgt`, `end_sgt` | First and last record of the session |',
     '| `gap_before_h` | Time since the end of the previous session (h); the testers do not record between sessions |',
     '| `n_rows` | Number of rows in the time series | ', '| `quality_flag` | Session quality flag |', '',
     '## Event logs (Repower cells)', '', 'One row per event recorded by the tester: `cell`, `session_id`, `event_no`, `description` (as recorded, e.g. `Test stopped by user.`, `End Volt`, `Auto continue test (E0061)`) and `time_sgt`.', '',
     '## Matching the per-cycle files to the time series', '',
     'A per-cycle workbook named `<session_id>_<k>.xlsx` holds the k-th discharge of that session, which is `cycle_id` k in the time series, and the charge that follows it. The Repower tester starts a new `cycle_id` at each charge, so for the Repower cells that charge is `cycle_id` k+1 (checked for every cycle of cell 001-1).', '',
     '## Aligning temperature with the electrical records', '',
     'Temperature is recorded every 1 s by the separate 40-channel logger and released as standalone files (`<tester>/Temperature/<cell>_temperature.csv`), including the micro-cycled cells 101-5 and 101-7, for which the temperatures are not integrated into the electrical files. To align the two, assign to each electrical row the logger reading of the same second (`timestamp_sgt` = `datetime`). Because the clocks were not documented as synchronised, offsets of up to about 20 s cannot be excluded (earlier exports of the same readings differ in time by up to about 20 s).', '']
open(os.path.join(DOC, 'TimeSeries_and_Sessions.md'), 'w', encoding='utf8').write(NL.join(T))

# ---------------------------------------------------------------- folder READMEs
open(os.path.join(BUILD, 'TimeSeries', 'README.md'), 'w', encoding='utf8').write(NL.join([
    '# TimeSeries', '', 'One gzip-compressed CSV per cell (22 files): every record of every session, with an absolute timestamp (SGT, UTC+08:00), the session identifier and the session quality flag. Column definitions: `Documentation/TimeSeries_and_Sessions.md`. Flags: `Documentation/Quality_Flags.md`.', '',
    'Read with pandas: `pd.read_csv("001-1_timeseries.csv.gz")` (several gzip members are concatenated; standard readers handle this).', '']))
open(os.path.join(BUILD, 'Sessions', 'README.md'), 'w', encoding='utf8').write(NL.join([
    '# Sessions', '', 'One session table per cell (`<cell>_sessions.csv`, 22 files) and one tester event log per Repower cell (`<cell>_events.csv`, 18 files). Column definitions: `Documentation/TimeSeries_and_Sessions.md`.', '']))
TR = os.path.join(BUILD, 'Temperature_README'); os.makedirs(TR, exist_ok=True)
for folder in ('Repower_001', 'Repower_002', 'Repower_003', 'Chroma_101'):
    cells = [c for c, v in CELLS.items() if v[4] == folder]
    rows = ['| File | Logger channel(s) | Readings | Test days | First day | Last day |', '|---|---|---:|---:|---|---|']
    for c in cells:
        rows.append(f'| `{c}_temperature.csv` | {CELLS[c][3].replace(";", ", ")} | {temp[c]["readings"]} | {temp[c]["days"]} | {temp[c]["first"]} | {temp[c]["last"]} |')
    extra = []
    if folder == 'Repower_001':
        extra.append('* Readings are identical to version 2. Each file ends on the last test day of its cell: the version 2 files of 001-3 and 001-8 also held readings from after the cells were taken off test.')
        extra.append('* Cells 001-1 and 001-2 exchanged thermocouple channels with their tester channels at 2023-01-04 12:29:29: 001-1 is T9 before and T10 after, 001-2 is T10 before and T9 after. Each file follows the physical cell.')
    if folder in ('Repower_002', 'Repower_003'):
        extra.append('* The version 2 files covered only June to August 2023 and had been taken from other exports, whose timestamps differ from those of the logger by up to about 20 s. Version 3 covers the whole test period from the logger record.')
    if folder == 'Repower_002':
        extra.append(f'* T21 (cell 002-5) reads high at rest and responds weakly to current; see `Documentation/Quality_Flags.md`.')
    if folder == 'Chroma_101':
        extra.append('* Two sensors per cell. 101-5 and 101-7 are the micro-cycled cells (`Micro_Cycling/Channel_5` and `Channel_7`); their temperatures are released only as these standalone files.')
        extra.append('* The Chroma temperature files of version 2 had been rebuilt from the cycle files (session start plus relative time, first cycle file of each session only). Version 3 takes all readings from the logger, with its own timestamps; the version 2 readings equal the logger readings 10 s later.')
    open(os.path.join(TR, folder + '.md'), 'w', encoding='utf8').write(NL.join([
        f'# {folder}: temperature', '',
        'Standalone surface-temperature records from the 40-channel thermocouple logger, one file per cell, every reading of the cell\'s sensor(s) on its test days (the logger recorded on test days only, so nights, weekends and holidays are not covered). Columns: `datetime` (SGT, UTC+08:00) and one temperature column per sensor (°C). Version 3 rebuilds every file from the logger\'s daily files over the whole test period of the cell; values are those recorded by the logger.', ''] + rows + [''] + extra + ['']))

stats = dict(per_cell=per_cell, flag_sessions=dict(flag_sessions), flag_cells={k: sorted(v) for k, v in flag_cells.items()},
             sessions_total=sess_total, rows_total=rows_total, events=events, t21=t21, temperature=temp,
             room_days=len(room))
json.dump(stats, open(os.path.join(BUILD, 'stats.json'), 'w'), indent=1)
print(json.dumps({k: v for k, v in stats.items() if k not in ('per_cell', 'temperature')}, indent=1))
