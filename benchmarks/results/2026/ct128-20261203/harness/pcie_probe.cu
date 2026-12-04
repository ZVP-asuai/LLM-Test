// pcie_probe.cu — матрица PCIe и P2P карт CT128 (GPU LAB, этап 2). Только измерение.
//
// Для каждой карты: H2D / D2H через pinned- и paged-память, 4 КиБ (задержка), 1 МиБ, 64 МиБ,
// медиана и минимум по повторам, контроль целостности каждой копии свернут с образцом.
// Для каждой упорядоченной пары: canAccessPeer, enablePeerAccess, атрибуты P2P,
// копия GPU -> GPU напрямую (cudaMemcpyPeer) и через хост (D2H + H2D), целостность.
// Карты сопоставляются с nvidia-smi по PCI BDF; результат — одна строка RESULT {json} (многострочная).
//
// Редакция 2026-12-04 (проба от 03.12 давала неверные D2H и peer-копии):
//   * D2H пишется в буфер того же типа (pinned / paged), что заявлен в ключе; приёмник перед копией чистится;
//   * перед H2D область на устройстве обнуляется — пропущенная копия видна при обратном чтении;
//   * peer-копия замеряется вместе с ожиданием обоих устройств: cudaMemcpyPeer документирована
//     как асинхронная, без ожидания часть вызовов возвращалась до завершения (min_gbps 166 ГБ/с невозможны).
//
// Сборка: /usr/local/cuda/bin/nvcc -O3 -std=c++17 -arch=sm_86 -o pcie_probe pcie_probe.cu
// Запуск: pcie_probe [повторов=21]        (все карты должны быть видимы; ничего не меняет)

#include <cuda_runtime.h>

#include <algorithm>
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <vector>

#define CK(x) do { cudaError_t e_ = (x); if (e_ != cudaSuccess) { \
    fprintf(stderr, "CUDA error %s at %s:%d\n", cudaGetErrorString(e_), __FILE__, __LINE__); return 2; } } while (0)

struct Dev {
    int ord = 0;
    std::string bus, name;
    void* buf = nullptr;        // 64 МиБ на устройстве
};

static double now_s() {
    using namespace std::chrono;
    return duration<double>(steady_clock::now().time_since_epoch()).count();
}

static uint32_t word(uint64_t i) {          // образец: биективная смесь номера слова
    uint64_t x = (i + 0x9E3779B97F4A7C15ULL) * 0xBF58476D1CE4E5B9ULL;
    return (uint32_t)((x >> 29) ^ (x >> 32));
}

static void fill(uint32_t* p, size_t n) { for (size_t i = 0; i < n; ++i) p[i] = word(i); }

static bool same(const uint32_t* p, size_t n, uint64_t& bad) {
    for (size_t i = 0; i < n; ++i) if (p[i] != word(i)) { bad = i; return false; }
    return true;
}

// Синхронная копия reps раз; медиана и минимум времени; after — контроль целостности на хосте.
static int timed(cudaMemcpyKind kind, void* dst, const void* src, size_t bytes, int reps,
                 uint32_t* check, double& med_s, double& min_s, int& mismatches) {
    std::vector<double> t(reps);
    mismatches = 0;
    for (int i = 0; i < reps; ++i) {
        double a = now_s();
        CK(cudaMemcpy(dst, src, bytes, kind));
        t[i] = now_s() - a;
    }
    std::sort(t.begin(), t.end());
    med_s = t[reps / 2];
    min_s = t[0];
    if (check) {
        uint64_t bad = 0;
        if (!same(check, bytes / 4, bad)) ++mismatches;
    }
    return 0;
}

// Копия с устройства a на устройство b через хост (пinned), контроль на хосте.
static int via_host(Dev& a, Dev& b, uint32_t* staging, size_t bytes, int reps,
                    double& med_s, int& mismatches) {
    std::vector<double> t(reps);
    mismatches = 0;
    for (int i = 0; i < reps; ++i) {
        double s = now_s();
        CK(cudaSetDevice(a.ord));
        CK(cudaMemcpy(staging, a.buf, bytes, cudaMemcpyDeviceToHost));
        CK(cudaSetDevice(b.ord));
        CK(cudaMemcpy(b.buf, staging, bytes, cudaMemcpyHostToDevice));
        t[i] = now_s() - s;
    }
    std::sort(t.begin(), t.end());
    med_s = t[reps / 2];
    // источник не менялся: сверяем staging с образцом после последнего повтора
    uint64_t bad = 0;
    if (!same(staging, bytes / 4, bad)) ++mismatches;
    return 0;
}

static double gbps(double seconds, size_t bytes) {
    return seconds > 0 ? (double)bytes / seconds / 1e9 : 0.0;
}

static std::string join(const std::vector<std::string>& parts, const char* sep) {
    std::string out;
    for (size_t i = 0; i < parts.size(); ++i) { if (i) out += sep; out += parts[i]; }
    return out;
}

int main(int argc, char** argv) {
    int reps = argc > 1 ? atoi(argv[1]) : 21;
    if (reps < 3 || reps > 1001) { fprintf(stderr, "bad reps\n"); return 1; }
    const size_t KIB4 = 4 * 1024, MIB1 = 1024 * 1024, MIB64 = 64 * 1024 * 1024;
    int count = 0;
    CK(cudaGetDeviceCount(&count));
    if (count < 2) { fprintf(stderr, "need at least 2 devices\n"); return 1; }
    std::vector<Dev> devs(count);
    for (int i = 0; i < count; ++i) {
        cudaDeviceProp p;
        CK(cudaGetDeviceProperties(&p, i));
        char bus[32] = {0};
        CK(cudaDeviceGetPCIBusId(bus, sizeof bus, i));
        devs[i].ord = i;
        devs[i].name = p.name;
        for (char* c = bus; *c; ++c) if (*c >= 'A' && *c <= 'F') *c += 32;   // как в nvidia-smi
        devs[i].bus = bus;
    }
    // упорядочиваем по BDF, чтобы выход не зависел от порядка перечисления
    std::sort(devs.begin(), devs.end(), [](const Dev& x, const Dev& y) { return x.bus < y.bus; });
    for (int i = 0; i < count; ++i) {
        CK(cudaSetDevice(devs[i].ord));
        if (cudaMalloc(&devs[i].buf, MIB64) != cudaSuccess) {       // на занятой карте — пропуск
            devs[i].buf = nullptr;
            cudaGetLastError();
        }
    }
    uint32_t *pinned = nullptr, *paged = nullptr, *check = nullptr, *stage2 = nullptr;
    bool pinned_ok = cudaHostAlloc((void**)&pinned, MIB64, cudaHostAllocDefault) == cudaSuccess;
    paged = (uint32_t*)malloc(MIB64);
    check = (uint32_t*)malloc(MIB64);
    stage2 = (uint32_t*)malloc(MIB64);
    if (!paged || !check || !stage2) { fprintf(stderr, "host alloc failed\n"); return 1; }
    fill(paged, MIB64 / 4);
    if (pinned_ok) fill(pinned, MIB64 / 4);
    std::vector<std::string> dev_json, pair_json;
    int rc = 0;
    for (int i = 0; i < count && rc == 0; ++i) {
        Dev& d = devs[i];
        if (!d.buf) { dev_json.push_back("    {\"bus\": \"" + d.bus + "\", \"error\": \"busy\"}"); continue; }
        CK(cudaSetDevice(d.ord));
        // образец на устройстве
        CK(cudaMemcpy(d.buf, pinned_ok ? pinned : paged, MIB64, cudaMemcpyHostToDevice));
        std::string out = "    {\"ord\": " + std::to_string(d.ord) + ", \"bus\": \"" + d.bus + "\", \"name\": \"" + d.name + "\", \"copies\": {";
        bool first = true;
        struct Item { const char* name; size_t bytes; cudaMemcpyKind kind; bool host_pinned; };
        const Item items[] = {
            {"4k", KIB4, cudaMemcpyHostToDevice, true}, {"4k", KIB4, cudaMemcpyDeviceToHost, true},
            {"1m", MIB1, cudaMemcpyHostToDevice, true}, {"1m", MIB1, cudaMemcpyDeviceToHost, true},
            {"64m", MIB64, cudaMemcpyHostToDevice, true}, {"64m", MIB64, cudaMemcpyDeviceToHost, true},
            {"4k", KIB4, cudaMemcpyHostToDevice, false}, {"4k", KIB4, cudaMemcpyDeviceToHost, false},
            {"1m", MIB1, cudaMemcpyHostToDevice, false}, {"1m", MIB1, cudaMemcpyDeviceToHost, false},
            {"64m", MIB64, cudaMemcpyHostToDevice, false}, {"64m", MIB64, cudaMemcpyDeviceToHost, false},
        };
        for (const Item& it : items) {
            if (it.host_pinned && !pinned_ok) continue;
            uint32_t* src = it.host_pinned ? pinned : paged;
            memset(check, 0, it.bytes);
            if (it.kind == cudaMemcpyDeviceToHost) {
                CK(cudaMemcpy(d.buf, src, it.bytes, cudaMemcpyHostToDevice));   // эталон на устройстве
                memset(src, 0, it.bytes);                                        // приёмник чистим: неудачная копия заметна
            } else {
                CK(cudaMemset(d.buf, 0, it.bytes));                              // старый образец на устройстве не считается
            }
            // D2H пишется в тот же буфер хоста (pinned или paged) и сверяется прямо в нём
            void *dst = it.kind == cudaMemcpyHostToDevice ? d.buf : (void*)src;
            const void* s = it.kind == cudaMemcpyHostToDevice ? (const void*)src : (const void*)d.buf;
            double med, mn; int mm;
            int r = timed(it.kind, dst, s, it.bytes, reps, it.kind == cudaMemcpyDeviceToHost ? src : nullptr, med, mn, mm);
            if (r) { rc = r; break; }
            if (it.kind == cudaMemcpyHostToDevice) {   // контроль: читаем назад и сверяем
                CK(cudaMemcpy(check, d.buf, it.bytes, cudaMemcpyDeviceToHost));
                uint64_t bad = 0;
                if (!same(check, it.bytes / 4, bad)) ++mm;
            }
            char buf[512];
            snprintf(buf, sizeof buf,
                     "%s\"%s_%s\": {\"med_us\": %.2f, \"min_us\": %.2f, \"med_gbps\": %.3f, \"mismatches\": %d}",
                     first ? "" : ", ", it.name, it.kind == cudaMemcpyHostToDevice ? (it.host_pinned ? "h2d" : "h2d_paged")
                                                                              : (it.host_pinned ? "d2h" : "d2h_paged"),
                     med * 1e6, mn * 1e6, gbps(med, it.bytes), mm);
            out += buf;
            first = false;
        }
        out += "}}";
        dev_json.push_back(out);
        printf("device %s done\n", d.bus.c_str());
        fflush(stdout);
    }
    // ---- P2P ----
    for (int i = 0; i < count && rc == 0; ++i) {
        for (int j = 0; j < count && rc == 0; ++j) {
            if (i == j || !devs[i].buf || !devs[j].buf) continue;
            Dev &a = devs[i], &b = devs[j];
            CK(cudaSetDevice(a.ord));
            int can = 0;
            cudaError_t ce = cudaDeviceCanAccessPeer(&can, a.ord, b.ord);
            cudaError_t ee = cudaDeviceEnablePeerAccess(b.ord, 0);
            int attr_access = -1, attr_atomic = -1, attr_rank = -1;
            cudaDeviceGetP2PAttribute(&attr_access, cudaDevP2PAttrAccessSupported, a.ord, b.ord);
            cudaDeviceGetP2PAttribute(&attr_atomic, cudaDevP2PAttrNativeAtomicSupported, a.ord, b.ord);
            cudaDeviceGetP2PAttribute(&attr_rank, cudaDevP2PAttrPerformanceRank, a.ord, b.ord);
            if (ee == cudaErrorPeerAccessAlreadyEnabled) ee = cudaSuccess;
            // записываем на a образец, на b нули
            CK(cudaSetDevice(a.ord));
            CK(cudaMemcpy(a.buf, pinned_ok ? pinned : paged, MIB64, cudaMemcpyHostToDevice));
            CK(cudaSetDevice(b.ord));
            CK(cudaMemset(b.buf, 0, MIB64));
            std::vector<double> t(reps);
            int mm_direct = 0;
            for (int r = 0; r < reps; ++r) {
                double s = now_s();
                cudaError_t e = cudaMemcpyPeer(b.buf, b.ord, a.buf, a.ord, MIB64);
                // ожидание обоих устройств — внутри замера (cudaMemcpyPeer асинхронна)
                CK(cudaSetDevice(b.ord));
                cudaError_t sb = cudaDeviceSynchronize();
                CK(cudaSetDevice(a.ord));
                cudaError_t sa = cudaDeviceSynchronize();
                t[r] = now_s() - s;
                if (e != cudaSuccess || sb != cudaSuccess || sa != cudaSuccess) { ++mm_direct; cudaGetLastError(); }
            }
            std::sort(t.begin(), t.end());
            // целостность: читаем b назад
            CK(cudaSetDevice(b.ord));
            CK(cudaMemcpy(check, b.buf, MIB64, cudaMemcpyDeviceToHost));
            uint64_t bad = 0;
            int mm = same(check, MIB64 / 4, bad) ? 0 : 1;
            // через хост
            double med_via; int mm_via;
            rc = via_host(a, b, stage2, MIB64, reps, med_via, mm_via);
            if (rc) break;
            CK(cudaSetDevice(b.ord));
            CK(cudaMemcpy(check, b.buf, MIB64, cudaMemcpyDeviceToHost));
            if (!same(check, MIB64 / 4, bad)) ++mm_via;
            char buf[1024];
            snprintf(buf, sizeof buf,
                     "    {\"a\": \"%s\", \"b\": \"%s\", \"can_access_peer\": %d, \"can_access_err\": \"%s\", "
                     "\"enable_err\": \"%s\", \"p2p_access_attr\": %d, \"p2p_native_atomic_attr\": %d, \"p2p_rank_attr\": %d, "
                     "\"peer_copy_64m\": {\"sync\": \"both devices\", \"med_gbps\": %.3f, \"min_gbps\": %.3f, \"errors\": %d, \"mismatches\": %d}, "
                     "\"via_host_64m\": {\"med_gbps\": %.3f, \"mismatches\": %d}}",
                     a.bus.c_str(), b.bus.c_str(), can, cudaGetErrorString(ce), cudaGetErrorString(ee),
                     attr_access, attr_atomic, attr_rank,
                     gbps(t[reps / 2], MIB64), gbps(t[0], MIB64), mm_direct, mm, gbps(med_via, MIB64), mm_via);
            pair_json.push_back(buf);
            printf("pair %s -> %s done\n", a.bus.c_str(), b.bus.c_str());
            fflush(stdout);
        }
    }
    std::string out = "{\n  \"method\": \"pcie_probe 2026-12-04: d2h into pinned/paged buffer of the named type; "
                      "h2d target zeroed before copy; peer copy waits for both devices\",\n"
                      "  \"reps\": " + std::to_string(reps) + ",\n  \"devices\": [\n" +
                      join(dev_json, ",\n") + "\n  ],\n  \"pairs\": [\n" + join(pair_json, ",\n") + "\n  ]\n}\n";
    printf("RESULT %s", out.c_str());
    for (int i = 0; i < count; ++i) if (devs[i].buf) cudaFree(devs[i].buf);
    if (pinned_ok) cudaFreeHost(pinned);
    free(paged); free(check); free(stage2);
    return rc;
}
