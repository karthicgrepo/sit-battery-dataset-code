"""Assemble the version 3 upload: README files, documentation, Data.zip and TimeSeries.zip.

Usage: python make_release.py V2_DATA BUILD UPLOAD
  V2_DATA  the Data folder of version 2 (per-cycle files, cycle summaries, micro-cycling files)
  BUILD    output of build_v3.py and make_docs.py
  UPLOAD   folder that receives README.md, README.txt, Data.zip, TimeSeries.zip, IRR_description.md
"""
import json, os, re, sys, zipfile
from collections import Counter

V2, BUILD, UP = sys.argv[1:4]
os.makedirs(UP, exist_ok=True)
S = json.load(open(os.path.join(BUILD, 'stats.json')))
DOC = os.path.join(BUILD, 'Documentation')
NL = chr(10)
EM, EN = chr(0x2014), chr(0x2013)

# ---------------------------------------------------------------- Thermocouple_Map.md (v3)
import csv
cmap = list(csv.DictReader(open(os.path.join(DOC, 'Cell_Channel_Map.csv'))))
L = ['# Thermocouple and channel map', '',
     'Each cell carries one surface thermocouple (Repower cells) or two (Chroma cells), read every 1 s by the 40-channel logger. Channels T1 to T26 are assigned to the 22 cells below; T27 to T40 were connected at positions in the rig that were not documented and are not released. The full map with validity dates is `Cell_Channel_Map.csv`.', '',
     '| Cell | Group | Tester | Tester channel(s) | Thermocouple channel(s) | Valid from (SGT) | Valid to (SGT) |', '|---|---|---|---|---|---|---|']
for r in cmap:
    L.append(f"| {r['cell']} | {r['group']} | {r['tester']} | {r['tester_channels']} | {r['thermocouple_channels'].replace(';', ', ')} | {r['valid_from_sgt']} | {r['valid_to_sgt']} |")
L += ['', '* Cells 001-1 and 001-2 exchanged tester channels and thermocouple channels at the session starting 2023-01-04 12:29:29. All released files follow the physical cell.',
      '* Paired channels (for example 5+6) drive one cell at up to 100 A; the tester records them as one channel at the full current.',
      '* The laboratory relabelled the Repower units during the campaign (#001 as #005, #002 as #003, #003 as #004). The released files keep the original numbering 001 to 003; some original file names carry the prefix 005, which belongs to tester #001.',
      '* 101-5 and 101-7 are the two micro-cycled cells, released as `Chroma_101/Micro_Cycling/Channel_5` and `Channel_7`.', '']
open(os.path.join(DOC, 'Thermocouple_Map.md'), 'w', encoding='utf8').write(NL.join(L))

# ---------------------------------------------------------------- Column_Descriptions.md (v2 text, corrected)
cd = open(os.path.join(V2, 'Documentation', 'Column_Descriptions.md'), encoding='utf8').read()
cd = cd.replace('- `<cycle>` ' + EM + ' total number of steps in the export batch', '- `<cycle>`: number carried over from the name of the original session file')
cd = cd.replace('- `<step>` ' + EM + ' sequential step number within the batch', '- `<step>`: position of the cycle in the session (the k-th discharge of the session; see `TimeSeries_and_Sessions.md`)')
cd = re.sub(r'\s' + EM + r'\s(?=[A-Za-z*`(0-9])', ': ', cd)        # "## X — Y" -> "## X: Y"
cd = cd.replace('| ' + EM + ' |', '| n/a |').replace(EM, ':')
cd = re.sub(r'(\d)' + EN + r'(\d)', r'\1 to \2', cd).replace('charge' + EN + 'discharge', 'charge/discharge').replace(EN, ' to ')
open(os.path.join(DOC, 'Column_Descriptions.md'), 'w', encoding='utf8').write(cd)

# ---------------------------------------------------------------- CHANGELOG.md
fs, fc = S['flag_sessions'], S['flag_cells']
CH = ['# Changelog', '',
      '## Version 3 (December 2026)', '',
      'Released with the revised Data Descriptor. No measured value of the earlier versions was changed.', '',
      f"* **New: per-cell time series** (`TimeSeries/`, 22 gzip-compressed CSV files, {S['rows_total']:,} rows in {S['sessions_total']:,} sessions), built from the original tester exports, with an absolute timestamp (SGT, UTC+08:00), the tester's cycle and step identifiers, the step type and a session quality flag on every row, including the rest phases.".replace(',', ' ', 0),
      f"* **New: session tables and event logs** (`Sessions/`): every session with its start, end, preceding gap and quality flag; the tester event log of each Repower cell ({sum(S['events'].values()):,} events).",
      f"* **Restored sessions, flagged.** Sessions left out of the earlier per-cycle files are included in the time series with quality flags: `not_in_v2` ({fs.get('not_in_v2', 0)} sessions), of which `protocol_deviation_1C` ({fs.get('protocol_deviation_1C', 0)} G3 sessions run with the 1C recipe); `tester_event` marks {fs.get('tester_event', 0)} sessions with a recorded tester fault or interruption; `reference_test` marks the {fs.get('reference_test', 0)} test files of the micro-cycled cells.",
      '* **Temperature files rebuilt** from the logger\'s daily files for every cell over its whole test period, with the logger\'s own timestamps. New files for the micro-cycled cells 101-5 and 101-7. For the Repower #001 cells the readings are identical to version 2. The version 2 files of the G2, G3 and Chroma cells had been assembled from other exports: they covered only part of the campaign (G2, G3) or of each test day (Chroma), and their timestamps differ from those of the logger by up to about 20 s. Each file ends on the last test day of its cell.',
      '* **New documentation:** `Cell_Channel_Map.csv`, `Quality_Flags.md`, `TimeSeries_and_Sessions.md`, `room_temperature_estimate.csv` (daily start-of-day estimate); `Thermocouple_Map.md` and `Column_Descriptions.md` corrected.',
      '* **Documentation folder:** the Chroma 17010 catalogue was removed, because the tester used is a Chroma 17011 system (its specification is cited in the Data Descriptor); the chamber catalogue file name was corrected to SM-408-CD-FB.',
      '* **Unchanged:** per-cycle files (`<tester>/Cycle_Data/`), cycle summaries (`Cycle_Summary/`) and micro-cycling files (`Chroma_101/Micro_Cycling/`). All capacity statistics of the Data Descriptor are computed from these curated files.', '',
      '## Version 2 (April 2026)', '', 'Per-cycle files, cycle summaries, temperature files for the 20 deep-cycled cells, micro-cycling files and documentation.', '']
open(os.path.join(DOC, 'CHANGELOG.md'), 'w', encoding='utf8').write(NL.join(CH))

# ---------------------------------------------------------------- zip contents
def v2_files():
    for dp, dn, fnames in os.walk(V2):
        rel = os.path.relpath(dp, V2).replace(os.sep, '/')
        for f in fnames:
            r = f if rel == '.' else f'{rel}/{f}'
            if rel == '.' and f.lower().startswith('readme'):
                continue                                   # replaced by the version 3 README
            if r.split('/')[1:2] == ['Temperature'] or (len(r.split('/')) > 1 and r.split('/')[1] == 'Temperature'):
                continue                                   # replaced by the rebuilt temperature files
            if r.startswith('Documentation/'):
                if f in ('Chroma_Tester_17010-EN.pdf', 'Column_Descriptions.md', 'Thermocouple_Map.md'):
                    continue
                if f.startswith('04 Battery Explosion Proof Chamber'):
                    yield os.path.join(dp, f), 'Documentation/Sanwood_SM-408-CD-FB_Catalogue.pdf'
                    continue
            yield os.path.join(dp, f), r


TESTER = {'001': 'Repower_001', '002': 'Repower_002', '003': 'Repower_003', '101': 'Chroma_101'}
entries = list(v2_files())
for f in sorted(os.listdir(os.path.join(BUILD, 'Temperature'))):
    entries.append((os.path.join(BUILD, 'Temperature', f), f'{TESTER[f[:3]]}/Temperature/{f}'))
for t, folder in TESTER.items():
    entries.append((os.path.join(BUILD, 'Temperature_README', folder + '.md'), f'{folder}/Temperature/README.md'))
for f in sorted(os.listdir(os.path.join(BUILD, 'Sessions'))):
    entries.append((os.path.join(BUILD, 'Sessions', f), f'Sessions/{f}'))
for f in ('Cell_Channel_Map.csv', 'Quality_Flags.md', 'TimeSeries_and_Sessions.md', 'room_temperature_estimate.csv',
          'CHANGELOG.md', 'Thermocouple_Map.md', 'Column_Descriptions.md'):
    entries.append((os.path.join(DOC, f), f'Documentation/{f}'))
ts_entries = [(os.path.join(BUILD, 'TimeSeries', f), f'TimeSeries/{f}') for f in sorted(os.listdir(os.path.join(BUILD, 'TimeSeries')))
              if f.endswith('.csv.gz') or f == 'README.md']

counts = Counter(); counts_ts = Counter()
for _, a in entries:
    counts[a.split('/')[0] + ('/' + a.split('/')[1] if a.split('/')[0] in TESTER.values() else '')] += 1
for _, a in ts_entries:
    counts_ts['TimeSeries'] += 1

# ---------------------------------------------------------------- README (landing page and inside Data/)
pc = S['per_cell']
README = f"""# SIT Battery Degradation Dataset (version 3)

**Repository:** Singapore Institute of Technology Institutional Research Repository (SIT IRR)
**Dataset DOI:** https://doi.org/10.25447/sit.32101523 (version 3)
**Companion code:** https://github.com/karthicgrepo/sit-battery-dataset-code (code DOI, all versions: https://doi.org/10.5281/zenodo.19769514)
**Licence:** Creative Commons Attribution 4.0 International (CC BY 4.0); companion code MIT
**Authors:** Karthickumar Ponnambalam, B. Sivaneasan, Anurag Sharma, Sze Sing Lee, Chew Beng Soh

## Overview

Ageing data for 22 large-format prismatic LiFePO4 cells (Narada FE50B, 50 Ah, 3.2 V nominal), cycled at the Singapore Institute of Technology from 1 March 2022 to 31 August 2023:

| Group | Cells | Discharge | Environment | Tester |
|---|---|---|---|---|
| G1 | 001-1 to 001-8, 101-1, 101-3 | 1C (50 A), full cycles | room temperature, each cell in a Li-ion safety bag | Repower #001, Chroma #101 |
| G2 | 002-1 to 002-4 | 1C (50 A), full cycles | 40 °C chamber | Repower #002 |
| G3 | 002-5, 002-7, 003-1, 003-3, 003-5, 003-7 | 2C (100 A), full cycles | 40 °C chamber | Repower #002, #003 |
| G4 | 101-5 (Channel_5), 101-7 (Channel_7) | micro-cycling near 50 % SoC | room temperature, in safety bags | Chroma #101 |

G1 and G4 started in March 2022, G2 and G3 on 6 October 2022. Fifteen deep-cycled cells were tested until 31 August 2023; cells 001-3, 001-8, 101-3, 003-1 and 003-5 (accelerated capacity fade) were taken off test between 17 May and 25 July 2023, and the micro-cycled cells completed their last session on 1 June 2023. Testers: Repower HRCDS-5V60A (three units) and a Chroma 17011 system with 17208M-6-30 modules; chamber: Sanwood SM-408-CD-FB at a 40 °C setpoint. Each cell carries one (Repower) or two (Chroma) surface thermocouples read every 1 s by a 40-channel logger on test days. No dedicated room-air sensor was installed; a daily start-of-day estimate of room temperature is provided.

## Files on this page

* `README.md`, `README.txt`: this description.
* `EXCEL_File_GUIDE.pdf`: structure of the per-cycle Excel files.
* `Data.zip`: the curated cycle-level dataset and the documentation (extracts to `Data/`).
* `TimeSeries.zip`: the complete per-cell time series (extracts to `Data/TimeSeries/`).

## Inside the archives

```
Data/
  Repower_001/, Repower_002/, Repower_003/, Chroma_101/
      Cycle_Data/<cell>/        one Excel workbook per charge/discharge cycle (Charge and Discharge sheets)
      Temperature/              one CSV per cell, every logger reading of the cell's sensor(s), absolute time
      Micro_Cycling/            (Chroma_101 only) daily files of the micro-cycled cells; reference tests in measurements/
  Cycle_Summary/                one CSV per deep-cycled cell: capacity, energy and duration of every half-cycle
  Sessions/                     one session table per cell; tester event log per Repower cell
  Documentation/                Quality_Flags.md, TimeSeries_and_Sessions.md, Cell_Channel_Map.csv,
                                Thermocouple_Map.md, Column_Descriptions.md, room_temperature_estimate.csv,
                                CHANGELOG.md, chamber catalogues
  TimeSeries/                   (TimeSeries.zip) one gzip-compressed CSV per cell: every tester record,
                                absolute timestamp (SGT, UTC+08:00), cycle and step identifiers, quality flag
```

## Complete records and curated data

The **per-cycle files and cycle summaries** (unchanged from version 2) are the curated cycle-level dataset; all capacity statistics of the Data Descriptor are computed from them. The **time series and session tables** are the complete standardised records: they contain every session in the original exports, including sessions left out of the curated files, each identified by a quality flag (`Documentation/Quality_Flags.md`). To reproduce the curated selection from the time series, keep the sessions whose flag does not contain `not_in_v2`.

## Notes

* Timestamps are local Singapore time (UTC+08:00). The tester and logger clocks were not documented as synchronised; align temperature with electrical rows by matching seconds.
* Current is negative in discharge.
* Cells 001-1 and 001-2 exchanged tester channels and thermocouple channels on 4 January 2023; every file follows the physical cell (`Documentation/Cell_Channel_Map.csv`).
* Initial capacities were measured at each group's own condition (rate, temperature, and for G2 and G3 after about 35 conditioning cycles), so they are not common beginning-of-life references. Use the maximum discharge capacity of the first five cycles as each cell's initial capacity.
* The original tester exports and logger files are not included (about 38 GB); they are available from the corresponding author on request. The pipeline that builds the time series, session tables and temperature files from them is in the companion code (`pipeline/`).

## Citation

Please cite the Data Descriptor and the dataset:

* Ponnambalam, K., Sivaneasan, B., Sharma, A., Lee, S. S. & Soh, C. B. Multi-condition ageing dataset for large-format prismatic LiFePO4 batteries with per-cell thermal monitoring. *Scientific Data* (under review).
* Ponnambalam, K., Sivaneasan, B., Sharma, A., Lee, S. S. & Soh, C. B. SIT Battery Data, version 3. SIT Institutional Research Repository. https://doi.org/10.25447/sit.32101523

Contact: the corresponding author of the Data Descriptor (Newcastle University, Singapore).
"""
for name in ('README.md', 'README.txt'):
    open(os.path.join(UP, name), 'w', encoding='utf8', newline=NL).write(README)
open(os.path.join(BUILD, 'README_data.md'), 'w', encoding='utf8', newline=NL).write(README)
entries.append((os.path.join(BUILD, 'README_data.md'), 'README.md'))

# ---------------------------------------------------------------- write archives
STORE = ('.xlsx', '.gz', '.pdf', '.zip')
def write_zip(path, items):
    with zipfile.ZipFile(path, 'w', allowZip64=True) as z:
        for src, arc in items:
            comp = zipfile.ZIP_STORED if arc.lower().endswith(STORE) else zipfile.ZIP_DEFLATED
            z.write(src, 'Data/' + arc, compress_type=comp, compresslevel=6 if comp == zipfile.ZIP_DEFLATED else None)
    return os.path.getsize(path)

size_ts = write_zip(os.path.join(UP, 'TimeSeries.zip'), ts_entries)
print('TimeSeries.zip', round(size_ts / 1e9, 2), 'GB', len(ts_entries), 'files', flush=True)
size_data = write_zip(os.path.join(UP, 'Data.zip'), entries)
print('Data.zip', round(size_data / 1e9, 2), 'GB', len(entries), 'files', flush=True)
raw_data = sum(os.path.getsize(s) for s, _ in entries)
raw_ts = sum(os.path.getsize(s) for s, _ in ts_entries)

# ---------------------------------------------------------------- IRR description
IRR = f"""Ageing dataset for 22 large-format prismatic LiFePO4 cells (Narada FE50B, 50 Ah, 3.2 V nominal) cycled at the Singapore Institute of Technology from 1 March 2022 to 31 August 2023, in four groups: full charge/discharge cycling at 1C in a room-temperature laboratory with each cell in a Li-ion safety bag (G1, 10 cells), at 1C in a 40 °C chamber (G2, 4 cells) and at 2C discharge in the 40 °C chamber (G3, 6 cells), and micro-cycling near 50 % state of charge at room temperature (G4, 2 cells). The cells were tested on three Repower HRCDS-5V60A testers and a Chroma 17011 system; each cell carries one or two surface thermocouples read every 1 s by a 40-channel logger on test days.

Version 3 (December 2026) provides: Data.zip, with one Excel workbook per charge/discharge cycle, per-cell cycle summary tables, the micro-cycling files, per-cell temperature files with absolute timestamps for all 22 cells, per-cell session tables and tester event logs, and documentation (quality flags, cell and channel map, column definitions, daily room-temperature estimate, changelog); and TimeSeries.zip, with one compressed CSV time series per cell containing every tester record with an absolute timestamp (Singapore time), the cycle and step identifiers and a session quality flag. Sessions left out of the curated cycle files of earlier versions are included in the time series and flagged. No measured value has been changed.

The dataset is described in: Ponnambalam, K., Sivaneasan, B., Sharma, A., Lee, S. S. & Soh, C. B. Multi-condition ageing dataset for large-format prismatic LiFePO4 batteries with per-cell thermal monitoring. Scientific Data (under review). Companion code (loader, notebooks and processing pipeline): https://github.com/karthicgrepo/sit-battery-dataset-code, https://doi.org/10.5281/zenodo.19769514.
"""
open(os.path.join(UP, 'IRR_description_v3.txt'), 'w', encoding='utf8', newline=NL).write(IRR)

manifest = dict(data_zip_bytes=size_data, timeseries_zip_bytes=size_ts, data_uncompressed_bytes=raw_data,
                timeseries_uncompressed_bytes=raw_ts, data_files=len(entries), timeseries_files=len(ts_entries),
                counts=dict(counts), counts_ts=dict(counts_ts))
json.dump(manifest, open(os.path.join(UP, 'manifest.json'), 'w'), indent=1)
print(json.dumps(manifest, indent=1))
for p in (os.path.join(UP, 'README.md'), os.path.join(UP, 'IRR_description_v3.txt'), os.path.join(DOC, 'CHANGELOG.md'),
          os.path.join(DOC, 'Quality_Flags.md'), os.path.join(DOC, 'TimeSeries_and_Sessions.md'), os.path.join(DOC, 'Thermocouple_Map.md'),
          os.path.join(DOC, 'Column_Descriptions.md')):
    t = open(p, encoding='utf8').read()
    if EM in t or EN in t:
        print('DASH LEFT IN', p)
