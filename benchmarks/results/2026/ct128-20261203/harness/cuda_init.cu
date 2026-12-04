// cuda_init.cu — проверка драйвера после обновления: версии, число устройств, UUID и PCI,
// запись и чтение буфера 64 МиБ на каждом устройстве с контролем.
//
// Сборка: nvcc -O2 -gencode arch=compute_86,code=[sm_86,compute_86] -L/opt/nvidia-host -l:libcuda.so.1
//          -o cuda_init cuda_init.cu
// (драйверный API cuInit требует libcuda; берётся действующая библиотека примонтированного драйвера)
#include <cuda.h>
#include <cuda_runtime.h>
#include <cstdio>
#include <cstring>
#include <vector>

__global__ void fill(int* p, int n) {
    int i = blockIdx.x * blockDim.x + threadIdx.x;
    if (i < n) p[i] = i * 3 + 1;
}

// UUID как в nvidia-smi: 8-4-4-4-12 шестнадцатеричных цифр по байтам массива.
static void hex(const unsigned char* b, char* out, int grouped) {
    static const int grp[5] = {4, 2, 2, 2, 6};
    int pos = 0, k = 0;
    for (int g = 0; g < 5; ++g) {
        for (int j = 0; j < grp[g]; ++j, ++k) pos += sprintf(out + pos, "%02x", b[k]);
        if (grouped && g < 4) out[pos++] = '-';
    }
    out[pos] = 0;
}

int main() {
    int rt = 0, dv = 0, n = 0, fail = 0;
    cudaRuntimeGetVersion(&rt);
    cudaDriverGetVersion(&dv);
    CUresult init = cuInit(0);
    printf("cuda_runtime_version %d\n", rt);
    printf("cuda_driver_version %d\n", dv);
    printf("cuInit %d\n", (int)init);
    cudaError_t e = cudaGetDeviceCount(&n);
    printf("device_count %d error %d %s\n", n, (int)e, cudaGetErrorString(e));
    const int cnt = 16 << 20;  // 16M int = 64 МиБ
    std::vector<int> h(cnt, 0);
    for (int i = 0; i < n; ++i) {
        cudaDeviceProp p;
        memset(&p, 0, sizeof(p));
        e = cudaGetDeviceProperties(&p, i);
        if (e != cudaSuccess) {
            printf("dev %d props_error %d %s\n", i, (int)e, cudaGetErrorString(e));
            ++fail;
            continue;
        }
        char flat[64], grouped[64];
        hex((const unsigned char*)p.uuid.bytes, flat, 0);
        hex((const unsigned char*)p.uuid.bytes, grouped, 1);
        int* d = nullptr;
        long long bad = 0;
        e = cudaSetDevice(i);
        if (e == cudaSuccess) e = cudaMalloc(&d, cnt * sizeof(int));
        if (e == cudaSuccess) {
            fill<<<(cnt + 1023) / 1024, 1024>>>(d, cnt);
            e = cudaGetLastError();
        }
        if (e == cudaSuccess) e = cudaDeviceSynchronize();
        if (e == cudaSuccess) e = cudaMemcpy(h.data(), d, cnt * sizeof(int), cudaMemcpyDeviceToHost);
        if (e == cudaSuccess) {
            for (int k = 0; k < cnt; ++k) bad += (h[k] != k * 3 + 1);
        } else {
            ++fail;
        }
        printf("dev %d name=[%s] uuid=%s grouped=%s pci=%04x:%02x:%02x.%d cc=%d.%d vram_mib=%u buffer_error=%d %s bad=%lld\n",
               i, p.name, flat, grouped, p.pciDomainID, p.pciBusID, (p.pciDeviceID >> 3) & 31, p.pciDeviceID & 7,
               p.major, p.minor, (unsigned)(p.totalGlobalMem >> 20), (int)e, cudaGetErrorString(e), bad);
        if (d) cudaFree(d);
        cudaDeviceReset();
    }
    printf("buffer_failures %d\n", fail);
    return (init == CUDA_SUCCESS && n > 0 && fail == 0) ? 0 : 1;
}
