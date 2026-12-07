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