# FIT GPS Cleaner

Removes GPS "teleport" sections from Garmin FIT activity files. These are short jumps of many kilometres to a wrong location and back, typically caused by GPS jamming. The cleaned file keeps every record, so heart rate, elevation and other data stay intact.

## Web page (recommended)

Open the page: **https://ingoor.github.io/fit-gps-cleaner/**

1. Drop a `.fit` file on the page, or choose one. It is cleaned immediately.
2. Optionally adjust **Jump size** (default 2 km) and **Same-place radius** (default 50 km).
3. Compare the original and cleaned plots, then select **Download cleaned .fit**.

You can also download `index.html` and open it locally; it is a single file with no dependencies.

**Privacy:** the page runs fully in your browser. Your file is never uploaded.

## Python script

```
pip install fit-tool
python fit_gps_cleaner.py input.fit output.fit [--jump-km 2] [--cluster-km 50] [--blank-only]
```

The script uses the same detection method but is older than the web page.

## How it works

The track is cut wherever two consecutive GPS points are more than the jump size apart. The pieces are grouped by location; the largest group is the real track. Positions in all other pieces are erased. The header and CRC are recalculated, and the output is verified. See [docs/design-notes.md](docs/design-notes.md) for details and known limitations.

## Licence

MIT. See [LICENSE](LICENSE).
