"""OSCAR 2 uncompressed little-endian event lists; epoch milliseconds throughout."""

import datetime as dt
import struct

CHANNELS = {
    "PressureSet": "cmH2O",
    "Pressure": "cmH2O",
    "EPAP": "cmH2O",
    "IPAP": "cmH2O",
    "Leak": "L/min",
    "LeakTotal": "L/min",
    "FlowRate": "L/min",
    "RespRate": "breaths/min",
    "TidalVolume": "mL",
    "MinuteVent": "L/min",
}
EVENTS = ("Hypopnea", "Obstructive", "ClearAirway", "Apnea", "RERA", "LeakSpan")


def decode(row, lo, hi):
    n = row["count"]
    raw, times = row["data_blob"], row["time_blob"]
    if row["compression_method"] or not raw or len(raw) != 2 * n:
        raise ValueError("Compressed or incomplete OSCAR event data")
    if times and len(times) == 4 * n:
        offsets = struct.unpack(f"<{n}I", times)
    elif not times and row["rate"] > 0 and row["event_type"] == 0:
        offsets = (round(i * row["rate"]) for i in range(n))
    else:
        raise ValueError("Unsupported OSCAR timestamps")
    result = []
    for offset, (value,) in zip(offsets, struct.iter_unpack("<h", raw), strict=True):
        t = row["first_time"] + offset
        if lo <= t < hi:
            result.append([t, round(value * row["gain"] + row["offset"], 4)])
    return result


def night(db, pid, day, channels, start_ms=None, end_ms=None):
    if set(channels) - CHANNELS.keys():
        raise ValueError("Unsupported channel")
    noon = dt.datetime.combine(dt.date.fromisoformat(day), dt.time(12))
    left = int(noon.timestamp() * 1000)
    right = int((noon + dt.timedelta(days=1)).timestamp() * 1000)
    lo = left if start_ms is None else start_ms
    hi = right if end_ms is None else end_ms
    if not left <= lo < hi <= right:
        raise ValueError("Use a positive interval within the local noon-to-noon window")
    if "FlowRate" in channels and hi - lo > 300000:
        raise ValueError("FlowRate requires a window of at most five minutes")
    sessions = db.query(
        """
        SELECT s.id,s.start_time,s.end_time,s.summary_only FROM sessions s
        JOIN machines m ON s.machine_id=m.id
        WHERE m.profile_id=? AND m.machine_type=1 AND s.enabled=1 AND s.start_time<? AND s.end_time>?
        ORDER BY s.start_time""",
        (pid, hi, lo),
    )
    result = {"window": [lo, hi], "units": {k: CHANNELS[k] for k in channels}, "sessions": []}
    for session in sessions:
        sid = session["id"]
        item = {
            "start": max(lo, session["start_time"]),
            "end": min(hi, session["end_time"]),
            "series": {},
            "events": [],
            "slices": [],
            "summary_only": bool(session["summary_only"]),
        }
        item["slices"] = [
            [max(lo, r["start_time"]), min(hi, r["end_time"]), r["status"]]
            for r in db.query(
                "SELECT * FROM session_slices WHERE session_id=? "
                "AND end_time>? AND start_time<? ORDER BY start_time",
                (sid, lo, hi),
            )
        ]
        for r in db.query(
            """
            SELECT c.channel_code,e.start_time,e.end_time FROM respiratory_events e
            JOIN channels c ON c.channel_id=e.channel_id AND c.profile_id=e.profile_id
            WHERE e.session_id=? AND e.start_time>=? AND e.start_time<? ORDER BY e.start_time""",
            (sid, lo, hi),
        ):
            if r["channel_code"] in EVENTS:
                item["events"].append([r["start_time"], r["end_time"], r["channel_code"]])
        for channel in dict.fromkeys(channels):
            rows = db.query(
                """
                SELECT l.*,d.data_blob,d.time_blob,d.compression_method FROM event_lists l
                JOIN event_data d ON d.eventlist_id=l.id
                JOIN channels c ON c.channel_id=l.channel_id AND c.profile_id=l.profile_id
                WHERE l.session_id=? AND c.channel_code=? AND l.last_time>=? AND l.first_time<?
                ORDER BY l.first_time""",
                (sid, channel, lo, hi),
            )
            samples = [p for row in rows for p in decode(row, lo, hi)]
            if samples:
                item["series"][channel] = samples
        result["sessions"].append(item)
    return result
