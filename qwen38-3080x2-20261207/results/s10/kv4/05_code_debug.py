def find_first_duplicate(nums):
    seen = {}
    for i, x in enumerate(nums):
        if x in seen:
            return seen[x]   # возвращает индекс первого вхождения
        seen[x] = i + 1
    return None

def find_first_duplicate(nums):
    seen = set()

    for x in nums:
        if x in seen:
            return x
        seen.add(x)

    return None

def find_first_duplicate_position(nums):
    seen = set()

    for i, x in enumerate(nums):
        if x in seen:
            return i
        seen.add(x)

    return None

def find_first_duplicate_position(nums):
    seen = set()

    for i, x in enumerate(nums, start=1):
        if x in seen:
            return i
        seen.add(x)

    return None

def find_first_duplicate(nums):
    seen = set()

    for x in nums:
        if x in seen:
            return x
        seen.add(x)

    return None