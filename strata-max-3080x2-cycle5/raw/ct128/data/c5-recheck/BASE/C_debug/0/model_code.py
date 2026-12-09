def find_first_duplicate(nums):
    seen = {}
    for i, x in enumerate(nums):
        if x in seen:
            return seen[x]
        seen[x] = i + 1
    return None
