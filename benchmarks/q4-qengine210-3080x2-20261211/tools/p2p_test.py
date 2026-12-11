import torch, time
torch.cuda.init()
n = torch.cuda.device_count()
print("device_count:", n)
for i in range(n):
    p = torch.cuda.get_device_properties(i)
    print(f"GPU{i}: {p.name}, total_mem={p.total_memory/1e9:.1f}GB, major={p.major}, minor={p.minor}")
print("=== can_access_peer (P2P capability) ===")
p2p = {}
for i in range(n):
    for j in range(n):
        if i == j:
            continue
        try:
            v = torch.cuda.can_access_peer(i, j)
        except Exception as e:
            v = f"ERR:{e}"
        p2p[(i, j)] = v
        print(f"  ({i}->{j}): {v}")
if n >= 2:
    N = 256 * 1024 * 1024  # 256M elems
    torch.cuda.set_device(0)
    x = torch.randn(N, device="cuda:0")
    torch.cuda.set_device(1)
    y = torch.empty(N, device="cuda:1")
    torch.cuda.synchronize(0); torch.cuda.synchronize(1)
    for _ in range(3):
        y.copy_(x)
    torch.cuda.synchronize(1)
    reps = 10
    t0 = time.time()
    for _ in range(reps):
        y.copy_(x)
    torch.cuda.synchronize(1)
    dt = time.time() - t0
    gb = N * x.element_size() * reps / dt / 1e9
    print(f"=== D2D copy GPU0->GPU1: {gb:.1f} GB/s (p2p={p2p.get((0,1))}) ===")
    # reverse
    t0 = time.time()
    for _ in range(reps):
        x.copy_(y)
    torch.cuda.synchronize(0)
    dt = time.time() - t0
    gb = N * x.element_size() * reps / dt / 1e9
    print(f"=== D2D copy GPU1->GPU0: {gb:.1f} GB/s (p2p={p2p.get((1,0))}) ===")
print("=== done ===")