#include <stdio.h>
#include <cuda_runtime.h>

int main() {
    int n = 0;
    cudaError_t e = cudaGetDeviceCount(&n);
    if (e != cudaSuccess) { printf("cudaGetDeviceCount err: %s\n", cudaGetErrorString(e)); return 1; }
    printf("device_count: %d\n", n);
    printf("=== cudaDeviceCanAccessPeer (definitive P2P check) ===\n");
    for (int i = 0; i < n; i++) {
        for (int j = 0; j < n; j++) {
            if (i == j) continue;
            int canAccess = -1;
            e = cudaDeviceCanAccessPeer(&canAccess, i, j);
            printf("  (%d->%d): canAccess=%d  err=%s\n", i, j, canAccess, cudaGetErrorString(e));
        }
    }
    return 0;
}