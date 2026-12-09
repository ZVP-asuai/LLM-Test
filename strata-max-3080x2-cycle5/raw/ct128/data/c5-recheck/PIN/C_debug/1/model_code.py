def find_first_duplicate(nums):
    seen = set()

    for x in nums:
        if x in seen:
            return x
        seen.add(x)

    return None


print(find_first_duplicate([1, 2, 3, 2, 4]))  # 2
print(find_first_duplicate([1, 1, 2]))        # 1
