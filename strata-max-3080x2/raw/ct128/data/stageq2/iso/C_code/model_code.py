def merge_intervals(intervals):
    if not intervals:
        return []

    sorted_intervals = sorted(intervals, key=lambda x: (x[0], x[1]))
    merged = []

    for start, end in sorted_intervals:
        if not merged or start > merged[-1][1]:
            merged.append([start, end])
        else:
            merged[-1][1] = max(merged[-1][1], end)

    return [tuple(interval) for interval in merged]


assert merge_intervals([]) == []
assert merge_intervals([(1, 3), (2, 4), (5, 6)]) == [(1, 4), (5, 6)]
assert merge_intervals([(5, 6), (1, 3), (2, 4)]) == [(1, 4), (5, 6)]
assert merge_intervals([(1, 2), (2, 3), (4, 5)]) == [(1, 3), (4, 5)]
