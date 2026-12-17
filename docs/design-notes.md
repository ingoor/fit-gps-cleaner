# Design notes

## Goal

Remove GPS "teleport" sections from Garmin FIT recordings without corrupting the file. These are jumps of about 150 km to a wrong location and back, caused by GPS jamming (observed in Israel). The main tool is a single-file web page that runs fully in the browser, with no upload and no Python needed.

## Design decisions

- **Detection without timestamps.** The track is cut wherever consecutive GPS points are more than "Jump size" apart. The pieces are grouped by location (single linkage, "Same-place radius"). The group with the most GPS points is the real track; all other pieces are treated as wrong. An earlier speed check failed, because multi-day recordings have overnight pauses, so a 150 km jump looked plausible after a long time gap.
- **Positions are erased, never records.** Every record is kept, so heart rate, elevation, temperature and other data stay continuous.
- **Byte-level editing.** The web page parses the FIT file at the byte level and copies the original bytes of all records. Only the position fields of bad records are overwritten with the invalid value (0x7FFFFFFF). It then recalculates the header size, header CRC and file CRC, and re-reads its own output to verify it. Unknown message types are preserved.
- **Lap and session summaries.** Start and end positions that point to the wrong place are blanked, and the session bounding box is recomputed from good points. Distance, ascent, calories and time totals are not recalculated.
- **Local page.** The page is meant to be opened locally or from a static host. All processing happens in the browser, so GPS data stays on the user's machine.
- **"Removed jumps" statistic.** Counts the separate times the track left the real location and came back. Several wrong pieces in a row count as one.
- **Activity details.** The Garmin Connect activity ID is not stored in the FIT file, so it is taken from the leading digits of the file name. "Description" shows the sport profile name, because the Garmin Connect title and description are not stored in the FIT file.

## Key FIT format facts

- Messages used: file_id (0), sport (12), session (18), lap (19), record (20), activity (34).
- Record fields: position_lat = field 0, position_long = field 1, as sint32 semicircles (degrees = value × 180 / 2^31). The value 0x7FFFFFFF means invalid and must be excluded from positions.
- Session fields: start_time = 2, sport = 5, total_elapsed_time = 7 (ms / 1000), total_timer_time = 8 (ms / 1000), total_distance = 9 (cm / 100), bounding box = 29 to 32.
- Lap start and end positions: fields 3 to 6.
- Activity: timestamp = 253, local_timestamp = 5.
- FIT epoch offset: 631065600 seconds (1989-12-31 UTC).
- Sport mapping in the page covers common sports (for example 1 = Running, 2 = Cycling, 11 = Walking, 17 = Hiking).

## Python version

`fit_gps_cleaner.py` uses the same detection method. It is older than the web page: it has no activity details and still has the `--blank-only` option. It needs `pip install fit-tool` and calls `fit.mark_dirty()` before `to_file`; otherwise the library re-emits the original bytes.

## Known limitations

- Total distance, ascent, calories and time totals come from the watch and are not recalculated, so total distance may still include the fake jumps.
- Real movement during a recording gap may leave a visible gap in the cleaned track.
- Large files: messages must be added one at a time, not spread into a single `push(...)` call, to avoid "Maximum call stack size exceeded".
