#include <cuda_bf16.h>
#include <cuda_fp16.h>
#include <cublas_v2.h>
#include <cmath>
#include <cstdio>
#include <cstdlib>

void check(int status) {
    if (status != 0) {
        std::fprintf(stderr, "CUDA/cuBLAS status %d\n", status);
        std::exit(1);
    }
}

template <typename T>
__global__ void fill(T *buffer, int count) {
    int index = blockIdx.x * blockDim.x + threadIdx.x;
    if (index < count) buffer[index] = static_cast<T>(0.5f);
}

template <typename T>
void measure(cublasHandle_t handle, const char *name, cudaDataType_t type,
             cublasComputeType_t compute) {
    constexpr int n = 4096;
    constexpr int count = n * n;
    constexpr int repeats = 8;
    const float alpha = 1.0f;
    const float beta = 0.0f;
    T *a, *b;
    float *result;
    check(cudaMalloc(&a, count * sizeof(T)));
    check(cudaMalloc(&b, count * sizeof(T)));
    check(cudaMalloc(&result, count * sizeof(float)));
    fill<<<count / 256, 256>>>(a, count);
    fill<<<count / 256, 256>>>(b, count);
    check(cudaDeviceSynchronize());

    auto gemm = [&] {
        check(cublasGemmEx(handle, CUBLAS_OP_N, CUBLAS_OP_N, n, n, n,
                           &alpha, a, type, n, b, type, n, &beta, result,
                           CUDA_R_32F, n, compute, CUBLAS_GEMM_DEFAULT));
    };
    gemm();
    cudaEvent_t start, end;
    check(cudaEventCreate(&start));
    check(cudaEventCreate(&end));
    check(cudaEventRecord(start));
    for (int i = 0; i < repeats; ++i) gemm();
    check(cudaEventRecord(end));
    check(cudaEventSynchronize(end));
    float milliseconds;
    check(cudaEventElapsedTime(&milliseconds, start, end));

    auto *host = new float[count];
    check(cudaMemcpy(host, result, count * sizeof(float), cudaMemcpyDeviceToHost));
    int mismatches = 0;
    for (int i = 0; i < count; ++i) mismatches += host[i] != n * 0.25f;
    std::printf("%s,%.3f,%.3f,%d\n", name, milliseconds / repeats,
                2.0 * n * n * n * repeats / milliseconds / 1e9, mismatches);
    delete[] host;
    check(cudaEventDestroy(start));
    check(cudaEventDestroy(end));
    check(cudaFree(a));
    check(cudaFree(b));
    check(cudaFree(result));
    if (mismatches) std::exit(2);
}

int main() {
    cublasHandle_t handle;
    check(cublasCreate(&handle));
    std::puts("precision,ms,tflops,mismatches");
    measure<__half>(handle, "FP16", CUDA_R_16F, CUBLAS_COMPUTE_32F);
    measure<__nv_bfloat16>(handle, "BF16", CUDA_R_16BF, CUBLAS_COMPUTE_32F);
    measure<float>(handle, "TF32", CUDA_R_32F, CUBLAS_COMPUTE_32F_FAST_TF32);
    check(cublasDestroy(handle));
}
