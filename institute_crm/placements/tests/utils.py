"""Shared test utilities for placements tests."""


def unwrap_data(res):
    """Extract payload from a DRF test response (raw or envelope)."""
    data = res.data
    if isinstance(data, dict) and "success" in data and "data" in data:
        return data["data"]
    return data


def as_results(data):
    """Normalize a list payload / paginated payload / envelope to a list."""
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for key in ("results", "data"):
            if isinstance(data.get(key), list):
                return data[key]
    return []
