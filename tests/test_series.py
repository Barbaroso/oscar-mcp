import datetime as dt
import struct
from types import SimpleNamespace

import pytest

from oscar_mcp.series import decode, night


def test_sparse_gain_and_clipping():
    row = dict(
        count=2,
        compression_method=0,
        data_blob=struct.pack("<hh", 70, 80),
        time_blob=struct.pack("<II", 0, 1000),
        first_time=100,
        gain=0.1,
        offset=0,
    )
    assert decode(row, 100, 1100) == [[100, 7]]
    row.update(time_blob=None, event_type=0, rate=200)
    assert decode(row, 300, 500) == [[300, 8]]
    with pytest.raises(ValueError):
        decode(dict(row, compression_method=1), 0, 2000)


def test_flow_limit():
    with pytest.raises(ValueError):
        night(None, 1, "2024-01-01", ["FlowRate"])


def test_summary_only_session_keeps_window_and_missing_channels():
    noon = int(dt.datetime(2024, 1, 1, 12).timestamp() * 1000)

    def query(sql, params):
        if "FROM sessions" in sql:
            assert params == (1, noon + 1000, noon)
            return [{"id": 13, "start_time": noon - 1000, "end_time": noon + 2000, "summary_only": 1}]
        return []

    data = night(SimpleNamespace(query=query), 1, "2024-01-01", ["Leak"], noon, noon + 1000)
    assert data["units"] == {"Leak": "L/min"}
    assert data["sessions"] == [
        {"start": noon, "end": noon + 1000, "summary_only": True, "series": {}, "slices": [], "events": []}
    ]
