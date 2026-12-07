# SIT Battery Degradation Dataset: Companion Code

[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.19769514.svg)](https://doi.org/10.5281/zenodo.19769514)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

Python utilities, Jupyter notebooks and the processing pipeline for the
**SIT Battery Degradation Dataset**:
22 large-format prismatic LiFePO₄ cells (50 Ah, 3.2 V nominal; Narada FE50B)
cycled at the Singapore Institute of Technology (SIT) from 1 March 2022 to 31 August 2023.

> **Dataset download (required):**
> The dataset (version 3) is published at the SIT Institutional Research Repository,
> DOI [10.25447/sit.32101523](https://doi.org/10.25447/sit.32101523):
> `Data.zip` (per-cycle files, cycle summaries, temperature files, session tables, documentation)
> and `TimeSeries.zip` (complete per-cell time series with absolute timestamps).
> Extract both so that `Data/` sits next to this repository:
>
> ```
> your-working-directory/
> ├── Data/                 ← downloaded from SIT IRR
> │   ├── Repower_001/  Repower_002/  Repower_003/  Chroma_101/
> │   ├── Cycle_Summary/  Sessions/  Documentation/
> │   └── TimeSeries/       ← from TimeSeries.zip
> └── sit-battery-dataset-code/   ← this repository
> ```

---

## Quick start

```bash
# 1  Clone this repository
git clone https://github.com/karthicgrepo/sit-battery-dataset-code.git
cd sit-battery-dataset-code

# 2  Create a virtual environment (recommended)
python -m venv .venv
.venv\Scripts\activate        # Windows
# source .venv/bin/activate   # Linux / macOS

# 3  Install dependencies
pip install -r requirements.txt

# 4  Launch Jupyter
jupyter notebook
```

Open **`01_quickstart.ipynb`** and follow the cells.

---

## Repository layout

```
sit-battery-dataset-code/
├── sit_utils/                    Python loader package (SITDataset / CellData)
├── pipeline/                     Processing pipeline of dataset version 3
│   ├── build_v3.py               original exports → time series, sessions, event logs, temperature files
│   ├── make_docs.py              documentation (quality flags, cell and channel map, column definitions)
│   └── make_release.py           README files and the Data.zip / TimeSeries.zip archives
├── 01_quickstart.ipynb           Load data, plot a cycle, view capacity fade
├── 02_capacity_fade_analysis.ipynb   Fade curves by group, G1 vs G2 and G2 vs G3 comparisons
├── 03_feature_extraction.ipynb   Per-cycle health indicators → feature_matrix.csv
├── 04_rul_prediction.ipynb       Baseline RUL prediction with censoring handled explicitly
├── CITATION.cff
├── requirements.txt
└── README.md
```

---

## `sit_utils` API

```python
from sit_utils import SITDataset

ds = SITDataset("../Data")      # point to the Data root
ds.list_cells()                 # → ['001-1', ..., '101-3', 'ch5', 'ch7']  (ch5 = 101-5, ch7 = 101-7)
ds.list_cells(group="G2")       # → cells in a specific group

cell = ds.get_cell("001-1")     # CellData instance
cell.num_cycles                 # → 876
cycle_df = cell.get_cycle(1)    # unified DataFrame (time_s, voltage_V, ...)
fade = cell.capacity_fade()     # DataFrame[cycle, capacity_Ah]

# Temperature (all 22 cells; one column per sensor)
temp_df = cell.load_temperature()   # DataFrame[datetime, temperature_C]

# Complete records of version 3
ts = cell.load_timeseries(curated_only=False,                        # every session, flagged
                          usecols=["timestamp_sgt", "session_id", "quality_flag",
                                   "cycle_id", "step_type", "voltage_V", "current_A"])
sessions = cell.load_sessions()     # one row per session: start, end, gap, quality flag
events = cell.load_events()         # tester event log (Repower cells)

# Micro-cycling (G4 cells: 101-5 / ch5 and 101-7 / ch7)
mc = ds.get_cell("101-5")
mc.list_micro_files()               # sorted list of the daily Chroma CSV files
mc_df = mc.load_micro_file(0)

# Group-level helpers
fade_all = ds.capacity_fade_all()
ds.plot_capacity_fade(groups=["G1", "G2"])
summary = ds.summary()
```

`curated_only=True` drops the sessions flagged `not_in_v2`, leaving the sessions of the
curated per-cycle files, from which all capacity statistics of the Data Descriptor are computed.
Timestamps are local Singapore time (UTC+08:00); current is negative in discharge.

---

## Experimental groups

| Group | Cells | Discharge | Environment | Cycling mode |
|-------|------:|:---------:|:-----------:|:------------:|
| G1 | 10 | 1C (50 A) | room temperature, each cell in a Li-ion safety bag | Deep cycling |
| G2 | 4 | 1C (50 A) | 40 °C chamber | Deep cycling |
| G3 | 6 | 2C (100 A) | 40 °C chamber | Deep cycling |
| G4 | 2 | n/a | room temperature, in safety bags | Micro-cycling near 50 % SoC |

The groups differ in more than one factor (thermal environment, tester, test duration), so
G1 vs G2 and G2 vs G3 are descriptive comparisons, not isolated temperature or C-rate effects.
Cells 001-3, 001-8, 101-3, 003-1 and 003-5 show accelerated capacity fade (final retention below
50 %) and were taken off test before 31 August 2023; decide explicitly how to treat them.

---

## Notebooks

| # | Notebook | What it does |
|---|----------|-------------|
| 1 | `01_quickstart` | Loads one cell, plots V/I/T for a single cycle, plots capacity fade, compares groups |
| 2 | `02_capacity_fade_analysis` | Overlays all 20 deep-cycling cells, compares G1 with G2 and G2 with G3, shows the spread within G1, retention statistics |
| 3 | `03_feature_extraction` | Extracts per-cycle health indicators and writes `feature_matrix.csv` (generated output, not in the repository) |
| 4 | `04_rul_prediction` | End of life at 80 % of each cell's initial capacity; per-cell curve extrapolation and cross-cell regression with leave-one-cell-out CV. Cells that had not reached end of life are right-censored: their last cycle is never used as an end-of-life cycle |

---

## Processing pipeline (dataset version 3)

`pipeline/build_v3.py` reads the original exports (the channel-split Repower session workbooks,
the Chroma Detail files and the daily files of the 40-channel thermocouple logger) and writes, for
each physical cell, the time series, the session table, the event log and the temperature file.
It applies the cell, channel and thermocouple map (cells 001-1 and 001-2 exchanged channels on
4 January 2023) and the session quality flags. No measured value is changed.

```bash
python pipeline/build_v3.py RAW_EXPORTS V2_DATA OUT --workers 8
python pipeline/make_docs.py OUT room_temperature_daily.csv
python pipeline/make_release.py V2_DATA OUT UPLOAD
```

The original exports (about 38 GB) are not part of the public release; they are available from the
corresponding author on request. The per-cycle files and cycle summaries come from the laboratory's
earlier processing and are unchanged in version 3.

---

## Requirements

- Python ≥ 3.9
- pandas, numpy, openpyxl, matplotlib, scikit-learn, jupyter (the pipeline needs only the standard library)

See `requirements.txt` for minimum versions.

---

## Citation

If you use this code or dataset, please cite the associated publication and the dataset:

> Ponnambalam, K., Sivaneasan, B., Sharma, A., Lee, S. S. & Soh, C. B.
> "Multi-condition ageing dataset for large-format prismatic LiFePO₄ batteries
> with per-cell thermal monitoring." *Scientific Data* (under review, 2026).
>
> Dataset (version 3): https://doi.org/10.25447/sit.32101523  
> Code: https://doi.org/10.5281/zenodo.19769514

---

## Authors

Karthickumar Ponnambalam¹, B. Sivaneasan², Anurag Sharma¹, Sze Sing Lee¹, Chew Beng Soh²

¹ Newcastle University, Singapore  
² Singapore Institute of Technology

---

## License

This code is released under the **MIT License**; see [LICENSE](LICENSE) for details.  
The accompanying dataset is released under **CC BY 4.0**.
