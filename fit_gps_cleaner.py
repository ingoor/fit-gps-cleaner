#!/usr/bin/env python3
"""
fit_gps_cleaner.py - remove GPS "teleport" sections from a Garmin FIT file.

Usage:
    python fit_gps_cleaner.py input.fit output.fit
    python fit_gps_cleaner.py input.fit output.fit --blank-only
    python fit_gps_cleaner.py input.fit output.fit --jump-km 1 --cluster-km 30

How it works:
    1. The track is cut into segments wherever consecutive GPS points are more
       than --jump-km apart (a walker cannot do that between two samples).
    2. Segments are grouped by location (single linkage, --cluster-km).
       The group with the most GPS points is the real track.
    3. Every segment outside that group is removed (or only its position is
       erased with --blank-only). Records without GPS that sit entirely inside
       a bad stretch are removed as well.
    This does not depend on timestamps, so overnight pauses in multi-day
    recordings do not confuse it. The file is re-encoded by fit-tool, which
    rebuilds the header and CRC.

Install:
    pip install fit-tool
"""
import argparse
import math
import statistics
import sys

from fit_tool.fit_file import FitFile
from fit_tool.profile.messages.lap_message import LapMessage
from fit_tool.profile.messages.record_message import RecordMessage
from fit_tool.profile.messages.session_message import SessionMessage


def haversine_m(lat1, lon1, lat2, lon2):
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def has_pos(msg):
    # FIT stores "no fix" as an invalid sentinel (0x7FFFFFFF), which decodes to
    # ~180 degrees, so check the value range as well as None.
    lat, lon = msg.position_lat, msg.position_long
    return (lat is not None and lon is not None
            and -90.0 <= lat <= 90.0 and -180.0 <= lon < 179.9999)


def main():
    ap = argparse.ArgumentParser(description="Remove GPS jumps from a FIT file")
    ap.add_argument("input")
    ap.add_argument("output")
    ap.add_argument("--jump-km", type=float, default=2.0,
                    help="distance between consecutive GPS points that starts a "
                         "new segment (default 2)")
    ap.add_argument("--cluster-km", type=float, default=50.0,
                    help="segments closer than this are considered the same "
                         "place (default 50)")
    ap.add_argument("--blank-only", action="store_true",
                    help="keep the records (heart rate, time, etc.) and only erase "
                         "the position of bad ones instead of deleting them")
    args = ap.parse_args()

    fit = FitFile.from_file(args.input)
    recs = fit.records

    # Indices of records that carry a position
    pos_idx = [i for i, r in enumerate(recs)
               if isinstance(r.message, RecordMessage) and has_pos(r.message)]
    if not pos_idx:
        sys.exit("No GPS positions found in file.")

    # 1. Segment the track at big jumps
    segments = [[pos_idx[0]]]
    for a, b in zip(pos_idx, pos_idx[1:]):
        ma, mb = recs[a].message, recs[b].message
        d = haversine_m(ma.position_lat, ma.position_long,
                        mb.position_lat, mb.position_long)
        if d > args.jump_km * 1000:
            segments.append([])
        segments[-1].append(b)

    # 2. Group segments by location (union-find, single linkage)
    centers = []
    for seg in segments:
        centers.append((
            statistics.median(recs[i].message.position_lat for i in seg),
            statistics.median(recs[i].message.position_long for i in seg)))
    parent = list(range(len(segments)))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for i in range(len(segments)):
        for j in range(i + 1, len(segments)):
            if haversine_m(*centers[i], *centers[j]) < args.cluster_km * 1000:
                parent[find(i)] = find(j)

    weight = {}
    for k, seg in enumerate(segments):
        weight[find(k)] = weight.get(find(k), 0) + len(seg)
    main_group = max(weight, key=weight.get)

    bad_pos = set()
    for k, seg in enumerate(segments):
        if find(k) != main_group:
            bad_pos.update(seg)

    # 3. Records without GPS: bad only if the neighbouring GPS records on both
    #    sides (or the only existing side) are bad.
    n = len(recs)
    prev_state = [None] * n   # state of nearest positioned record before i
    state = None
    pos_set = set(pos_idx)
    for i in range(n):
        if i in pos_set:
            state = i in bad_pos
        prev_state[i] = state
    next_state = [None] * n
    state = None
    for i in range(n - 1, -1, -1):
        if i in pos_set:
            state = i in bad_pos
        next_state[i] = state

    bad_ids = set(bad_pos)
    for i in range(n):
        m = recs[i].message
        if i in pos_set or not isinstance(m, RecordMessage):
            continue
        p, q = prev_state[i], next_state[i]
        sides = [s for s in (p, q) if s is not None]
        if sides and all(sides):
            bad_ids.add(i)

    # Build output
    new_records = []
    good_lats, good_lons = [], []
    for i, rec in enumerate(recs):
        m = rec.message
        if i in bad_ids:
            if args.blank_only:
                if has_pos(m):
                    m.position_lat = None
                    m.position_long = None
                new_records.append(rec)
            continue
        if i in pos_set:
            good_lats.append(m.position_lat)
            good_lons.append(m.position_long)
        new_records.append(rec)

    # 4. Fix lap/session summaries that may point to the wrong place
    sample = list(zip(good_lats, good_lons))[::50] or list(zip(good_lats, good_lons))

    def near_track(lat, lon):
        return (lat is not None and lon is not None and
                any(haversine_m(lat, lon, a, b) < args.cluster_km * 1000
                    for a, b in sample))

    for rec in new_records:
        m = rec.message
        if isinstance(m, LapMessage):
            if not near_track(m.start_position_lat, m.start_position_long):
                m.start_position_lat = None
                m.start_position_long = None
            if not near_track(m.end_position_lat, m.end_position_long):
                m.end_position_lat = None
                m.end_position_long = None
        elif isinstance(m, SessionMessage):
            if not near_track(m.start_position_lat, m.start_position_long):
                m.start_position_lat = None
                m.start_position_long = None
            if good_lats:
                m.nec_lat, m.nec_long = max(good_lats), max(good_lons)
                m.swc_lat, m.swc_long = min(good_lats), min(good_lons)

    fit.records = new_records
    fit.mark_dirty()  # structural change: forces full re-encode with new sizes/CRC
    fit.to_file(args.output)

    bad_gps = len(bad_pos)
    action = "blanked" if args.blank_only else "removed"
    print(f"{len(segments)} segments found, {len(set(find(k) for k in range(len(segments))))} location group(s).")
    print(f"GPS points: {len(pos_idx)}, {action} {bad_gps} ({bad_gps / len(pos_idx):.1%}).")
    print(f"FIT messages: {n} -> {len(new_records)}")
    print(f"Written: {args.output}")


if __name__ == "__main__":
    main()
