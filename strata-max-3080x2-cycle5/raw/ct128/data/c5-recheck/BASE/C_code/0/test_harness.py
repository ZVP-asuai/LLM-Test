import sys
sys.path.insert(0, '/root/strata-research-20261208/c5-recheck/BASE/C_code/0')
from model_code import merge_intervals
assert merge_intervals([]) == []
assert merge_intervals([(1, 3), (2, 4), (5, 7)]) == [(1, 4), (5, 7)]
assert merge_intervals([(2, 3), (1, 2)]) == [(1, 3)]
assert merge_intervals([(1, 9), (2, 3)]) == [(1, 9)]
assert merge_intervals([(1, 2), (3, 4), (5, 6)]) == [(1, 2), (3, 4), (5, 6)]
assert merge_intervals([(1, 2), (2, 3), (3, 4)]) == [(1, 4)]
assert merge_intervals([(5, 5)]) in ([(5, 5)], [])
assert merge_intervals([(3, 1)]) in ([(1, 3)], [(3, 1)])
assert merge_intervals([(0, 0), (0, 0)]) in ([(0, 0)], [])
print('HARNESS_9_OK')
