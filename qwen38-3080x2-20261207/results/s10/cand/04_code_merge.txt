from typing import List, Tuple


def merge_intervals(intervals: List[Tuple[int, int]]) -> List[Tuple[int, int]]:
    if not intervals:
        return []

    normalized = []
    for start, end in intervals:
        if start > end:
            start, end = end, start
        normalized.append((start, end))

    normalized.sort()

    merged = [normalized[0]]

    for start, end in normalized[1:]:
        last_start, last_end = merged[-1]

        if start <= last_end:
            if end > last_end:
                merged[-1] = (last_start, end)
        else:
            merged.append((start, end))

    return merged


assert merge_intervals([]) == []
assert merge_intervals([(1, 3), (2, 4), (5, 7)]) == [(1, 4), (5, 7)]
assert merge_intervals([(5, 7), (1, 3), (2, 4)]) == [(1, 4), (5, 7)]
assert merge_intervals([(1, 2), (2, 3), (4, 5)]) == [(1, 3), (4, 5)]