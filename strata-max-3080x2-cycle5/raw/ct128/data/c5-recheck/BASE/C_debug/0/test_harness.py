import sys
sys.path.insert(0, '/root/strata-research-20261208/c5-recheck/BASE/C_debug/0')
from model_code import find_first_duplicate
assert find_first_duplicate([1, 2, 3, 2, 4]) in (2, 3)
assert find_first_duplicate([1, 2, 3, 4, 2]) in (2, 4)
assert find_first_duplicate([]) is None
assert find_first_duplicate([1, 2, 3]) is None
assert find_first_duplicate([9, 9]) in (1, 9)
print('DEBUG_HARNESS_OK')
