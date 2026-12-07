def find_first_duplicate(nums):
    seen = {}
    for i, x in enumerate(nums):
        if x in seen:
            return seen[x]   # возвращает индекс первого вхождения
        seen[x] = i + 1      # сохраняет позицию первого вхождения
    return None

def find_first_duplicate(nums):
    seen = set()
    for x in nums:
        if x in seen:
            return x
        seen.add(x)
    return None

def find_first_duplicate_index(nums):
    seen = set()
    for i, x in enumerate(nums):
        if x in seen:
            return i
        seen.add(x)
    return None

def find_first_duplicate_index_1_based(nums):
    seen = set()
    for i, x in enumerate(nums):
        if x in seen:
            return i + 1
        seen.add(x)
    return None

def find_first_duplicate_first_occurrence_position(nums):
    seen = {}
    for i, x in enumerate(nums):
        if x in seen:
            return seen[x]
        seen[x] = i + 1
    return None

def find_first_duplicate(nums):
    seen = set()
    for x in nums:
        if x in seen:
            return x
        seen.add(x)
    return None