def merge_intervals(intervals):
    if not intervals:
        return []

    normalized = []
    for start, end in intervals:
        if start > end:
            start, end = end, start
        normalized.append((start, end))

    normalized.sort(key=lambda x: (x[0], x[1]))

    merged = []
    for start, end in normalized:
        if not merged or start > merged[-1][1]:
            merged.append((start, end))
        else:
            if end > merged[-1][1]:
                merged[-1] = (merged[-1][0], end)

    return merged


assert merge_intervals([]) == []
assert merge_intervals([(1, 3), (2, 4), (5, 7)]) == [(1, 4), (5, 7)]
assert merge_intervals([(5, 7), (1, 3), (2, 4)]) == [(1, 4), (5, 7)]
assert merge_intervals([(1, 2), (2, 3), (4, 5)]) == [(1, 3), (4, 5)]