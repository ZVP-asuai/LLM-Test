def find_first_duplicate_index(nums):
    seen = set()

    for i, x in enumerate(nums):
        if x in seen:
            return i
        seen.add(x)

    return None


print(find_first_duplicate_index([1, 2, 3, 2, 4]))  # 3
print(find_first_duplicate_index([1, 1, 2]))        # 1
