// vram_check.cu — проверка видеопамяти одной карты для GPU LAB CT128.
// Только измерение: ничего не меняет в настройках карты.
//
// 1. Паттерны на всей свободной памяти (solid, walking bit, checkerboard, address-hash),
//    сверка на устройстве; последний паттерн дополнительно сверяется на хосте целиком.
// 2. GEMM-стресс на тензорных ядрах: A и B — точные малые целые в fp16, аккумулятор fp32,
//    результат математически точен и побитно воспроизводим. Рабочий набор переносится
//    по всей памяти, чередуется с проходами address-hash. Эталон — первый прогон,
//    плюс выборочная проверка на хосте и полная сверка через PCIe.
// 3. Саморегулирование: при температуре ядра >= 66 C (nvidia-smi по UUID) пауза до 61 C.
//
// Сборка (CT128):
//   /usr/local/cuda/bin/nvcc -O3 -std=c++17 -arch=sm_86 -o vram_check vram_check.cu
// Запуск:
//   CUDA_VISIBLE_DEVICES=<UUID> vram_check <GPU-UUID> [секунды_стресса=600] [seed=1]
// Коды выхода: 0 PASS, 1 FAIL (ошибки памяти или математики), 2 CUDA error / отказ, 3 тепловой останов.

#include <cuda_runtime.h>
#include <cuda_fp16.h>
#include <mma.h>

#include <algorithm>
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <thread>
#include <vector>

using namespace nvcuda;
using Clock = std::chrono::steady_clock;

static double now_s() {
  return std::chrono::duration<double>(Clock::now().time_since_epoch()).count();
}

#define CK(x) do { cudaError_t e_ = (x); if (e_ != cudaSuccess) { \
  printf("CUDA_ERROR %s at line %d: %s\n", #x, __LINE__, cudaGetErrorString(e_)); \
  fflush(stdout); return 2; } } while (0)

// Температура и мощность через nvidia-smi по UUID (nvml.h в toolkit CT128 отсутствует).
static bool gpu_read(const char* uuid, int& temp_c, double& power_w) {
  std::string cmd = std::string("nvidia-smi -i ") + uuid +
                    " --query-gpu=temperature.gpu,power.draw --format=csv,noheader,nounits 2>/dev/null";
  FILE* f = popen(cmd.c_str(), "r");
  if (!f) return false;
  char buf[128] = {0};
  size_t got = fread(buf, 1, sizeof(buf) - 1, f);
  pclose(f);
  double t = 0, p = 0;
  if (!got || sscanf(buf, "%lf, %lf", &t, &p) != 2) return false;
  temp_c = (int)t;
  power_w = p;
  return true;
}

struct Bad { unsigned long long idx, got, exp; };

__host__ __device__ __forceinline__ uint64_t mix(uint64_t x) {
  x += 0x9e3779b97f4a7c15ULL;
  x = (x ^ (x >> 30)) * 0xbf58476d1ce4e5b9ULL;
  x = (x ^ (x >> 27)) * 0x94d049bb133111ebULL;
  return x ^ (x >> 31);
}

// Ожидаемое значение слова с АБСОЛЮТНЫМ индексом i.
__device__ __forceinline__ uint64_t expected(uint64_t i, int pattern, uint64_t salt) {
  switch (pattern) {
    case 0: return salt;                                                          // solid
    case 1: return 1ULL << (i & 63);                                              // walking 1
    case 2: return ~(1ULL << (i & 63));                                           // walking 0
    case 3: return ((i >> 7) & 1) ? ~0ULL : 0ULL;                                 // 1 KiB checkerboard
    case 4: return ((i >> 12) & 1) ? 0x5555555555555555ULL : 0xAAAAAAAAAAAAAAAAULL;  // 32 KiB blocks
    default: return mix(i ^ salt);                                                // address hash
  }
}

__global__ void kFill(uint64_t* __restrict__ buf, size_t n, uint64_t index_base, int pattern, uint64_t salt) {
  size_t i = blockIdx.x * (size_t)blockDim.x + threadIdx.x;
  size_t stride = (size_t)gridDim.x * blockDim.x;
  for (; i < n; i += stride) buf[i] = expected(index_base + i, pattern, salt);
}

__global__ void kVerify(const uint64_t* __restrict__ buf, size_t n, uint64_t index_base, int pattern,
                        uint64_t salt, unsigned long long* errors, Bad* bad) {
  size_t i = blockIdx.x * (size_t)blockDim.x + threadIdx.x;
  size_t stride = (size_t)gridDim.x * blockDim.x;
  for (; i < n; i += stride) {
    uint64_t got = buf[i];
    uint64_t exp = expected(index_base + i, pattern, salt);
    if (got != exp) {
      unsigned long long k = atomicAdd(errors, 1ULL);
      if (k < 32) { bad[k].idx = index_base + i; bad[k].got = got; bad[k].exp = exp; }
    }
  }
}

// Проверить address-hash с солью salt, записать hash с солью salt+1 (следующий проход).
__global__ void kSweep(uint64_t* __restrict__ buf, size_t n, uint64_t index_base, uint64_t salt,
                       unsigned long long* errors, Bad* bad) {
  size_t i = blockIdx.x * (size_t)blockDim.x + threadIdx.x;
  size_t stride = (size_t)gridDim.x * blockDim.x;
  for (; i < n; i += stride) {
    uint64_t got = buf[i];
    uint64_t exp = mix((index_base + i) ^ salt);
    if (got != exp) {
      unsigned long long k = atomicAdd(errors, 1ULL);
      if (k < 32) { bad[k].idx = index_base + i; bad[k].got = got; bad[k].exp = exp; }
    }
    buf[i] = mix((index_base + i) ^ (salt + 1));
  }
}

// C = A * B; A (MxK), B (KxN), C (MxN) — все row-major. Тайл 128x128, шаг k=16, 8 варпов.
__global__ void gemm(const __half* __restrict__ A, const __half* __restrict__ Bm,
                     float* __restrict__ C, int M, int N, int K) {
  __shared__ __align__(32) __half As[128][16];
  __shared__ __align__(32) __half Bs[16][128];
  const int blockRow = blockIdx.y, blockCol = blockIdx.x;
  const int warpId = threadIdx.x / 32;
  const int warpRow = warpId / 2, warpCol = warpId % 2;  // варп обрабатывает 32x64
  wmma::fragment<wmma::accumulator, 16, 16, 16, float> acc[2][4];
  for (int i = 0; i < 2; ++i)
    for (int j = 0; j < 4; ++j) wmma::fill_fragment(acc[i][j], 0.0f);
  for (int k0 = 0; k0 < K; k0 += 16) {
    __syncthreads();
    for (int e = threadIdx.x; e < 128 * 16; e += 256) {
      int r = e / 16, c = e % 16;
      As[r][c] = A[(size_t)(blockRow * 128 + r) * K + k0 + c];
    }
    for (int e = threadIdx.x; e < 16 * 128; e += 256) {
      int r = e / 128, c = e % 128;
      Bs[r][c] = Bm[(size_t)(k0 + r) * N + blockCol * 128 + c];
    }
    __syncthreads();
    wmma::fragment<wmma::matrix_a, 16, 16, 16, __half, wmma::row_major> a[2];
    wmma::fragment<wmma::matrix_b, 16, 16, 16, __half, wmma::row_major> b[4];
    for (int i = 0; i < 2; ++i) wmma::load_matrix_sync(a[i], &As[warpRow * 32 + i * 16][0], 16);
    for (int j = 0; j < 4; ++j) wmma::load_matrix_sync(b[j], &Bs[0][warpCol * 64 + j * 16], 128);
    for (int i = 0; i < 2; ++i)
      for (int j = 0; j < 4; ++j) wmma::mma_sync(acc[i][j], a[i], b[j], acc[i][j]);
  }
  for (int i = 0; i < 2; ++i)
    for (int j = 0; j < 4; ++j)
      wmma::store_matrix_sync(&C[(size_t)(blockRow * 128 + warpRow * 32 + i * 16) * N +
                                 blockCol * 128 + warpCol * 64 + j * 16],
                              acc[i][j], N, wmma::mem_row_major);
}

__global__ void kCmp(const float* __restrict__ a, const float* __restrict__ b, size_t n,
                     unsigned long long* errors, Bad* bad) {
  size_t i = blockIdx.x * (size_t)blockDim.x + threadIdx.x;
  size_t stride = (size_t)gridDim.x * blockDim.x;
  for (; i < n; i += stride) {
    float x = a[i], y = b[i];
    if (x != y) {
      unsigned long long k = atomicAdd(errors, 1ULL);
      if (k < 32) {
        bad[k].idx = i;
        memcpy(&bad[k].got, &x, 4);
        memcpy(&bad[k].exp, &y, 4);
      }
    }
  }
}

static void print_bad(const char* tag, unsigned long long* err_dev, Bad* bad_dev) {
  unsigned long long errs = 0;
  cudaMemcpy(&errs, err_dev, 8, cudaMemcpyDeviceToHost);
  Bad host_bad[32];
  cudaMemcpy(host_bad, bad_dev, sizeof(host_bad), cudaMemcpyDeviceToHost);
  printf("%s errors=%llu\n", tag, errs);
  for (unsigned long long k = 0; k < errs && k < 32; ++k)
    printf("  BAD word_index=%llu got=0x%016llx expected=0x%016llx\n",
           host_bad[k].idx, host_bad[k].got, host_bad[k].exp);
  fflush(stdout);
}

static uint64_t next_rand(uint64_t& s) {
  s ^= s << 13; s ^= s >> 7; s ^= s << 17;
  return s;
}

int main(int argc, char** argv) {
  if (argc < 2) {
    printf("usage: vram_check <GPU-UUID> [stress_s=600] [seed=1]\n");
    return 2;
  }
  const char* uuid = argv[1];
  int stress_s = argc > 2 ? atoi(argv[2]) : 600;
  uint64_t seed = argc > 3 ? strtoull(argv[3], nullptr, 10) : 1;
  setvbuf(stdout, nullptr, _IOLBF, 0);

  // Счётчики для итоговой строки.
  unsigned long long pattern_errors = 0, gemm_iters = 0, gemm_bad_iters = 0, spot_errors = 0,
                      host_checks = 0, sweeps = 0, sweep_errors = 0, therm_pauses = 0;
  double gemm_ms_sum = 0, max_temp = 0, max_power = 0, stress_elapsed = 0;
  size_t total_b = 0, alloc = 0;
  char name[128] = "?";
  int smi_temp = 0;
  double smi_power = 0;
  // Чтение раз в раунд (~10 с): при ошибке nvidia-smi возвращаем последнее известное значение.
  auto gpu_read_now = [&]() { int t = smi_temp; double p = smi_power; if (gpu_read(uuid, t, p)) { smi_temp = t; smi_power = p; } };
  auto gpu_temp = [&]() -> int { return smi_temp; };
  auto gpu_power = [&]() -> double { return smi_power; };
  // Итог: одна строка RESULT {json}; exit_code — то же, что код возврата процесса.
  auto emit = [&](int status, const char* note) {
    double tflops = gemm_iters ? 2.0 * 8192.0 * 8192.0 * 8192 * gemm_iters / (gemm_ms_sum / 1000.0) / 1e12 : 0;
    const char* verdict = status == 0 ? "PASS" : status == 3 ? "THERMAL_STOP" : "FAIL";
    gpu_read_now();
    printf("SMI_AFTER temp_c=%d power_w=%.2f\n", gpu_temp(), gpu_power());
    printf("RESULT {\"result\":\"%s\",\"exit_code\":%d,\"note\":\"%s\",\"uuid\":\"%s\",\"name\":\"%s\","
           "\"vram_total_mib\":%llu,\"vram_tested_mib\":%llu,\"vram_tested_pct\":%.1f,"
           "\"pattern_errors\":%llu,\"gemm_iters\":%llu,\"gemm_bad_iters\":%llu,\"gemm_spot_errors\":%llu,"
           "\"host_full_checks\":%llu,\"sweeps\":%llu,\"sweep_errors\":%llu,\"gemm_tflops_avg\":%.1f,"
           "\"stress_s\":%.1f,\"max_temp_c\":%.0f,\"max_power_w\":%.1f,\"thermal_pauses\":%llu}\n",
           verdict, status, note, uuid, name, (unsigned long long)(total_b >> 20),
           (unsigned long long)(alloc >> 20), total_b ? 100.0 * alloc / total_b : 0.0,
           pattern_errors, gemm_iters, gemm_bad_iters, spot_errors, host_checks, sweeps,
           sweep_errors, tflops, stress_elapsed, max_temp, max_power, therm_pauses);
    fflush(stdout);
    return status;
  };

  int ndev = 0;
  CK(cudaGetDeviceCount(&ndev));
  if (ndev != 1) {
    printf("REFUSE: expected exactly 1 visible CUDA device, got %d (set CUDA_VISIBLE_DEVICES)\n", ndev);
    return 2;
  }
  if (!gpu_read(uuid, smi_temp, smi_power)) {
    printf("REFUSE: nvidia-smi does not know UUID %s\n", uuid);
    return 2;
  }

  cudaDeviceProp prop;
  CK(cudaGetDeviceProperties(&prop, 0));
  snprintf(name, sizeof(name), "%s", prop.name);
  size_t free_b = 0;
  CK(cudaMemGetInfo(&free_b, &total_b));
  size_t reserve = std::min<size_t>((size_t)192 << 20, free_b >> 4);
  alloc = (free_b - reserve) & ~(size_t)((2 << 20) - 1);
  uint64_t* dev = nullptr;
  CK(cudaMalloc(&dev, alloc));
  size_t n = alloc / 8;
  printf("DEVICE %s cc=%d.%d sm=%d total=%zu MiB alloc=%zu MiB (%.1f%% of total)\n", prop.name,
         prop.major, prop.minor, prop.multiProcessorCount, total_b >> 20, alloc >> 20,
         100.0 * alloc / total_b);
  printf("SMI_BEFORE temp_c=%d power_w=%.2f\n", gpu_temp(), gpu_power());

  unsigned long long* err_dev = nullptr;
  Bad* bad_dev = nullptr;
  CK(cudaMalloc(&err_dev, 8));
  CK(cudaMalloc(&bad_dev, sizeof(Bad) * 32));
  const dim3 grid(1024), block(256);

  // ---------- 1. Паттерны ----------
  struct Pat { int pattern; uint64_t salt; const char* name; };
  std::vector<Pat> pats = {
      {0, 0, "zeros"}, {0, ~0ULL, "ones"}, {0, 0x5555555555555555ULL, "0x55"},
      {0, 0xAAAAAAAAAAAAAAAAULL, "0xAA"}, {0, mix(seed), "seed-solid"},
      {1, 0, "walk1"}, {2, 0, "walk0"}, {3, 0, "checker1k"}, {4, 0, "blocks32k"},
      {5, seed, "hash-1"}, {5, seed + 1, "hash-2"}, {5, seed + 2, "hash-3"}};
  for (const Pat& p : pats) {
    double t0 = now_s();
    CK(cudaMemset(err_dev, 0, 8));
    kFill<<<grid, block>>>(dev, n, 0, p.pattern, p.salt);
    CK(cudaGetLastError());
    CK(cudaDeviceSynchronize());
    kVerify<<<grid, block>>>(dev, n, 0, p.pattern, p.salt, err_dev, bad_dev);
    CK(cudaGetLastError());
    CK(cudaDeviceSynchronize());
    unsigned long long errs = 0;
    CK(cudaMemcpy(&errs, err_dev, 8, cudaMemcpyDeviceToHost));
    printf("PATTERN %-11s salt=0x%016llx errors=%llu time_s=%.2f\n", p.name,
           (unsigned long long)p.salt, errs, now_s() - t0);
    pattern_errors += errs;
    if (errs) { print_bad("PATTERN", err_dev, bad_dev); return emit(1, "pattern mismatch"); }
  }
  {
    // Полная сверка последнего паттерна на хосте (весь объём через PCIe).
    double t0 = now_s();
    std::vector<uint64_t> hostbuf(n);
    CK(cudaMemcpy(hostbuf.data(), dev, alloc, cudaMemcpyDeviceToHost));
    unsigned long long host_errors = 0;
    for (size_t i = 0; i < n; ++i) {
      uint64_t exp = mix(i ^ (seed + 2));
      if (hostbuf[i] != exp) {
        if (host_errors < 32)
          printf("  BAD_HOST word_index=%llu got=0x%016llx expected=0x%016llx\n",
                 (unsigned long long)i, (unsigned long long)hostbuf[i], (unsigned long long)exp);
        ++host_errors;
      }
    }
    printf("PATTERN host-full-check errors=%llu time_s=%.2f\n", host_errors, now_s() - t0);
    pattern_errors += host_errors;
    if (host_errors) return emit(1, "host full check mismatch");
  }

  // ---------- 2. GEMM-стресс ----------
  const int M = 8192, N = 8192, K = 8192;
  const size_t A_BYTES = (size_t)M * K * 2, B_BYTES = (size_t)K * N * 2, C_BYTES = (size_t)M * N * 4;
  const size_t HOME_BYTES = A_BYTES + B_BYTES + C_BYTES;  // 512 MiB
  const size_t rest_off = HOME_BYTES / 8;                  // в словах
  const size_t rest_n = n - rest_off;
  if (alloc < HOME_BYTES + ((size_t)1536 << 20)) return emit(1, "allocation too small for the stress layout");
  char* base = (char*)dev;
  const __half* A_home = (const __half*)base;
  const __half* B_home = (const __half*)(base + A_BYTES);
  float* C_home = (float*)(base + A_BYTES + B_BYTES);

  std::vector<__half> hA((size_t)M * K), hB((size_t)K * N);
  uint64_t rs = seed * 0x2545F4914F6CDD1DULL + 12345;
  for (auto& h : hA) h = __float2half_rn((float)(next_rand(rs) & 7));
  for (auto& h : hB) h = __float2half_rn((float)(next_rand(rs) & 7));
  CK(cudaMemcpy((void*)A_home, hA.data(), A_BYTES, cudaMemcpyHostToDevice));
  CK(cudaMemcpy((void*)B_home, hB.data(), B_BYTES, cudaMemcpyHostToDevice));

  dim3 ggrid(N / 128, M / 128);
  cudaEvent_t ev0, ev1;
  cudaEventCreate(&ev0);
  cudaEventCreate(&ev1);
  auto run_gemm = [&](const __half* A, const __half* B, float* C) -> float {
    cudaEventRecord(ev0);
    gemm<<<ggrid, 256>>>(A, B, C, M, N, K);
    cudaEventRecord(ev1);
    cudaError_t e = cudaGetLastError();
    if (e != cudaSuccess) { printf("CUDA_ERROR gemm launch: %s\n", cudaGetErrorString(e)); return -1.0f; }
    if (cudaEventSynchronize(ev1) != cudaSuccess) {
      printf("CUDA_ERROR gemm sync: %s\n", cudaGetErrorString(cudaGetLastError()));
      return -1.0f;
    }
    float ms = 0;
    cudaEventElapsedTime(&ms, ev0, ev1);
    return ms;
  };
  std::vector<float> hC0((size_t)M * N), hC((size_t)M * N);
  float ms0 = run_gemm(A_home, B_home, C_home);
  if (ms0 < 0) return emit(2, "reference gemm failed");
  CK(cudaMemcpy(hC0.data(), C_home, C_BYTES, cudaMemcpyDeviceToHost));
  {
    // Выборочная проверка на хосте: суммы малых целых в double точны.
    const int SPOT = 256;
    for (int s = 0; s < SPOT; ++s) {
      int i = (int)(next_rand(rs) % M), j = (int)(next_rand(rs) % N);
      double acc = 0;
      for (int k = 0; k < K; ++k)
        acc += (double)__half2float(hA[(size_t)i * K + k]) * (double)__half2float(hB[(size_t)k * N + j]);
      float got = hC0[(size_t)i * N + j];
      if ((float)acc != got) {
        if (spot_errors < 8) printf("  SPOT_MISMATCH i=%d j=%d got=%.1f expected=%.1f\n", i, j, (double)got, acc);
        ++spot_errors;
      }
    }
    printf("GEMM reference: first run %.1f ms (%.1f TFLOPS), spot-check %d entries errors=%llu\n",
           ms0, 2.0 * M * N * K / ms0 / 1e9, SPOT, spot_errors);
  }
  if (spot_errors) return emit(1, "spot check mismatch on the reference gemm");

  int status = 0;
  double t_stress0 = now_s(), t_end = t_stress0 + stress_s;
  uint64_t salt = seed + 2;  // память после паттернов содержит mix(i ^ (seed+2))
  const size_t max_base = rest_n * 8 - HOME_BYTES;
  for (int round = 0; status == 0 && now_s() < t_end; ++round) {
    for (int p = 0; p < 4 && status == 0; ++p) {
      CK(cudaMemset(err_dev, 0, 8));
      kSweep<<<grid, block>>>(dev + rest_off, rest_n, rest_off, salt, err_dev, bad_dev);
      CK(cudaGetLastError());
      CK(cudaDeviceSynchronize());
      unsigned long long errs = 0;
      CK(cudaMemcpy(&errs, err_dev, 8, cudaMemcpyDeviceToHost));
      ++sweeps;
      sweep_errors += errs;
      salt += 1;
      if (errs) { print_bad("SWEEP", err_dev, bad_dev); status = 1; }
    }
    int iters_round = 0;
    for (int it = 0; it < 200 && status == 0; ++it) {
      size_t rel = (((size_t)(round * 200 + it) * (96ULL << 20)) % max_base) & ~(size_t)((2 << 20) - 1);
      __half* Ab = (__half*)(base + HOME_BYTES + rel);
      __half* Bb = (__half*)((char*)Ab + A_BYTES);
      float* Cb = (float*)((char*)Bb + B_BYTES);
      CK(cudaMemcpy(Ab, A_home, A_BYTES, cudaMemcpyDeviceToDevice));
      CK(cudaMemcpy(Bb, B_home, B_BYTES, cudaMemcpyDeviceToDevice));
      float ms = run_gemm(Ab, Bb, Cb);
      if (ms < 0) { status = 2; break; }
      gemm_ms_sum += ms;
      CK(cudaMemset(err_dev, 0, 8));
      kCmp<<<grid, block>>>(Cb, C_home, (size_t)M * N, err_dev, bad_dev);
      CK(cudaGetLastError());
      CK(cudaDeviceSynchronize());
      unsigned long long errs = 0;
      CK(cudaMemcpy(&errs, err_dev, 8, cudaMemcpyDeviceToHost));
      ++gemm_iters;
      ++iters_round;
      if (errs) { ++gemm_bad_iters; print_bad("GEMM", err_dev, bad_dev); status = 1; break; }
      // Полная сверка через PCIe каждые 2000 прогонов.
      if (gemm_iters % 2000 == 0) {
        CK(cudaMemcpy(hC.data(), Cb, C_BYTES, cudaMemcpyDeviceToHost));
        ++host_checks;
        if (memcmp(hC.data(), hC0.data(), C_BYTES) != 0) {
          printf("HOST_CHECK mismatch after %llu gemm iterations\n", gemm_iters);
          status = 1;
          break;
        }
      }
      // Сразу вернуть address-hash в область рабочего набора: память всегда согласована
      // с ожидаемым паттерном, поэтому следующий проход sweep корректен.
      kFill<<<grid, block>>>((uint64_t*)Ab, HOME_BYTES / 8, rest_off + rel / 8, 5, salt);
      CK(cudaGetLastError());
      CK(cudaDeviceSynchronize());
    }
    if (status != 0) break;
    gpu_read_now();
    max_temp = std::max(max_temp, (double)gpu_temp());
    max_power = std::max(max_power, gpu_power());
    if (gpu_temp() >= 66) {
      ++therm_pauses;
      double until = std::min(t_end + 120.0, now_s() + 180.0);
      do {
        std::this_thread::sleep_for(std::chrono::milliseconds(250));
        gpu_read_now();
        max_temp = std::max(max_temp, (double)gpu_temp());
      } while (now_s() < until && gpu_temp() >= 61);
      if (gpu_temp() >= 61) { printf("THERMAL_STOP temp_c=%d\n", gpu_temp()); status = 3; }
    }
    printf("PROGRESS t=%.0fs round=%d gemm_iters=%llu sweeps=%llu temp_c=%d power_w=%.2f\n",
           now_s() - t_stress0, round, gemm_iters, sweeps, gpu_temp(), gpu_power());
  }
  stress_elapsed = now_s() - t_stress0;
  if (status == 0) {
    // Домашние копии A, B и эталон C не должны измениться.
    std::vector<__half> tA(hA.size()), tB(hB.size());
    CK(cudaMemcpy(tA.data(), A_home, A_BYTES, cudaMemcpyDeviceToHost));
    CK(cudaMemcpy(tB.data(), B_home, B_BYTES, cudaMemcpyDeviceToHost));
    CK(cudaMemcpy(hC.data(), C_home, C_BYTES, cudaMemcpyDeviceToHost));
    if (memcmp(tA.data(), hA.data(), A_BYTES) != 0) { printf("HOME_A corrupted\n"); status = 1; }
    if (memcmp(tB.data(), hB.data(), B_BYTES) != 0) { printf("HOME_B corrupted\n"); status = 1; }
    if (memcmp(hC.data(), hC0.data(), C_BYTES) != 0) { printf("HOME_CREF corrupted\n"); status = 1; }
  }
  cudaFree(dev);
  cudaFree(err_dev);
  cudaFree(bad_dev);
  return emit(status, status == 0 ? "all checks passed" : status == 3 ? "thermal stop" : "mismatch during stress");
}
