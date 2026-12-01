// STRATA_SELECT_TWO_PASS (qsa_two_pass.hpp) against today's prompt scorer, GPU, synthetic, no model: for prompt
// chunks of 256 queries at depths from 2K to 256K and several kinds of keys (normal, indexer-like, wide magnitudes,
// small integers with exact ties, near-duplicate and duplicate keys), qsa_block_topk over the two-pass row must return
// exactly the ids it returns over qsa_block_scores_tc's row, every scored-again block must hold today's score bit for
// bit, and every kept single-pass score must lie inside its bound (qsa_two_pass_check's counters).  Then, for the
// larger cases, the time of each scorer (one synthetic run, not a benchmark).  Needs CUDA sm_80+ (77 = skipped
// otherwise, and on HIP).
#include "strata/kernels/qsa.hpp"
#include "strata/kernels/qsa_select.hpp"
#include "strata/kernels/qsa_two_pass.hpp"

#include <cuda_runtime.h>

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <random>
#include <string>
#include <vector>

namespace k = strata::kernels;
namespace tp = strata::kernels::two_pass;

namespace {
void ck(cudaError_t e) {
    if (e != cudaSuccess) {
        std::fprintf(stderr, "CUDA: %s\n", cudaGetErrorString(e));
        std::exit(2);
    }
}

enum Kind { kNormal, kIndexer, kWide, kSmall, kNear, kDup, kKinds };
const char* kKindName[kKinds] = {"normal", "indexer-like", "wide magnitudes", "small integers", "near-duplicate keys",
                                 "duplicate keys"};

struct Case { int64_t ctx, queries; Kind kind; bool time; };

// stride: the score row's stride in blocks; 0 = the case's own (ctx / 4 + 2), else the engine's (--max-context 262144:
// 65,538, so qsa_block_topk takes the engine's dispatch on this card)
bool run(const Case& c, int64_t stride) {
    const auto s = k::qsa_real_shapes();
    const int64_t D = s.idx_dim, H = s.idx_n_head, own = c.ctx / s.idx_block + 2;
    const int64_t max_blocks = stride > own ? stride : own;
    const int64_t nq = c.queries, nq_cap = 256, cap = k::qsa_selection_width(k::kTopkMaxCells, s);
    std::mt19937 rng(94137 + (unsigned) c.ctx + 13 * (unsigned) c.queries + 1009 * (unsigned) c.kind);
    std::normal_distribution<float> nd(0.f, 1.f);
    std::uniform_int_distribution<int> small(-3, 3), expo(-16, 16), coin(0, 9);
    std::vector<float> pooled((size_t) (max_blocks * D)), dead((size_t) D), q((size_t) (nq * H * D));
    auto unit = [&](float* v, int n, float norm) {
        double ss = 0;
        for (int i = 0; i < n; ++i) ss += (double) v[i] * v[i];
        const float f = ss > 0 ? (float) (norm / std::sqrt(ss)) : 0.f;
        for (int i = 0; i < n; ++i) v[i] *= f;
    };
    for (int64_t b = 0; b < max_blocks; ++b) {
        float* kb = pooled.data() + b * D;
        if (c.kind == kIndexer) {   // the mean of 4 RMS-normed cell keys, as the indexer pools them
            for (int i = 0; i < D; ++i) kb[i] = 0.f;
            for (int cell = 0; cell < 4; ++cell) {
                float ck_[128];
                for (int i = 0; i < D; ++i) ck_[i] = nd(rng);
                unit(ck_, (int) D, std::sqrt((float) D));
                for (int i = 0; i < D; ++i) kb[i] += 0.25f * ck_[i];
            }
        } else if (c.kind == kNear && b > 0 && coin(rng) < 5) {   // half the keys a hair from the one before
            for (int i = 0; i < D; ++i) kb[i] = kb[i - D] * (1.0f + 1e-6f * nd(rng));
        } else if (c.kind == kDup && b >= 8 && coin(rng) < 5) {   // half the keys copies of an earlier one: exact ties
            const int64_t src = (int64_t) (rng() % (uint32_t) b);
            std::memcpy(kb, pooled.data() + src * D, (size_t) D * 4);
        } else {
            for (int i = 0; i < D; ++i) {
                if (c.kind == kWide) kb[i] = coin(rng) == 0 ? 0.f : std::ldexp(nd(rng), expo(rng));
                else if (c.kind == kSmall) kb[i] = (float) small(rng);
                else kb[i] = nd(rng);
            }
        }
    }
    for (auto& v : dead) v = nd(rng);
    for (int64_t i = 0; i < nq; ++i)
        for (int64_t h = 0; h < H; ++h) {
            float* qh = q.data() + (i * H + h) * D;
            if (c.kind == kIndexer) {   // RMS-normed, leaning towards a few keys (a peaked score row)
                for (int j = 0; j < D; ++j) qh[j] = nd(rng);
                for (int r = 0; r < 3; ++r) {
                    const float* kb = pooled.data() + (int64_t) (rng() % (uint32_t) (max_blocks - 2)) * D;
                    for (int j = 0; j < D; ++j) qh[j] += 0.5f * kb[j];
                }
                unit(qh, (int) D, std::sqrt((float) D));
            } else {
                for (int j = 0; j < D; ++j) {
                    if (c.kind == kWide) qh[j] = coin(rng) == 0 ? 0.f : std::ldexp(nd(rng), expo(rng));
                    else if (c.kind == kSmall) qh[j] = (float) small(rng);
                    else qh[j] = nd(rng);
                }
            }
        }
    std::vector<int32_t> steps((size_t) (nq * k::kStepCount));
    for (int64_t i = 0; i < nq; ++i) {
        int32_t* st = steps.data() + i * k::kStepCount;
        const int64_t pos = c.ctx - nq + i;
        st[k::kStepPos] = (int32_t) pos;
        st[k::kStepNKv] = (int32_t) (pos + 1);
        st[k::kStepNBid] = (int32_t) ((pos + 1) / s.idx_block);
        st[k::kStepWidth] = (int32_t) k::qsa_selection_width(pos + 1, s);
    }
    const int64_t last_nbid = steps[(size_t) ((nq - 1) * k::kStepCount + k::kStepNBid)], active = last_nbid + 1;
    float *dp, *dd, *dq, *ref, *two;
    int32_t *dt, *ref_ids, *two_ids;
    void* scratch;
    setenv("STRATA_QSA_TP1_PRECONVERT","1",1);
    const uint64_t sbytes = k::qsa_two_pass_scratch_bytes(nq_cap, max_blocks);
    setenv("STRATA_QSA_TP1_PRECONVERT","0",1);
    const uint64_t base_bytes=k::qsa_two_pass_scratch_bytes(nq_cap,max_blocks);
    if(sbytes-base_bytes!=(uint64_t)max_blocks*D*4)std::exit(5);
    const size_t n_sc = (size_t) (nq * max_blocks), n_id = (size_t) (nq * cap);
    ck(cudaMalloc(&dp, pooled.size() * 4)); ck(cudaMalloc(&dd, dead.size() * 4)); ck(cudaMalloc(&dq, q.size() * 4));
    ck(cudaMalloc(&dt, steps.size() * 4)); ck(cudaMalloc(&ref, n_sc * 4)); ck(cudaMalloc(&two, n_sc * 4));
    ck(cudaMalloc(&ref_ids, n_id * 4)); ck(cudaMalloc(&two_ids, n_id * 4)); ck(cudaMalloc(&scratch, sbytes));
    ck(cudaMemcpy(dp, pooled.data(), pooled.size() * 4, cudaMemcpyHostToDevice));
    ck(cudaMemcpy(dd, dead.data(), dead.size() * 4, cudaMemcpyHostToDevice));
    ck(cudaMemcpy(dq, q.data(), q.size() * 4, cudaMemcpyHostToDevice));
    ck(cudaMemcpy(dt, steps.data(), steps.size() * 4, cudaMemcpyHostToDevice));
    ck(cudaMemset(ref, 0x7f, n_sc * 4)); ck(cudaMemset(two, 0x3e, n_sc * 4));
    ck(cudaMemset(ref_ids, 0xff, n_id * 4)); ck(cudaMemset(two_ids, 0xee, n_id * 4));
    if (!k::qsa_block_scores_tc(dp, dd, dq, dt, nq, max_blocks, s, ref, nullptr, active)) {
        std::puts("SKIP: no tensor-core scorer on this card");
        std::exit(77);
    }
    k::qsa_block_topk(ref, dt, nq, max_blocks, cap, s, ref_ids, nullptr, active);
    bool ok_all=true;
    std::vector<int32_t> a(n_id),b(n_id);
    ck(cudaMemcpy(a.data(),ref_ids,n_id*4,cudaMemcpyDeviceToHost));
    cudaEvent_t e0,e1; ck(cudaEventCreate(&e0)); ck(cudaEventCreate(&e1));
    const int order[]={0,1,1,0,1,0,0,1};
    for(int arm=0;arm<8;++arm){
        int ntiles=order[arm];
        setenv("STRATA_QSA_TP1_PRECONVERT",std::to_string(ntiles).c_str(),1);
        auto key=[&](){if(!k::qsa_two_pass_keys(dp,last_nbid,nq_cap,max_blocks,scratch,sbytes,nullptr))std::exit(4);};
        key();ck(cudaDeviceSynchronize());
        ck(cudaEventRecord(e0));for(int j=0;j<7;++j)key();ck(cudaEventRecord(e1));ck(cudaEventSynchronize(e1));
        float key_ms;ck(cudaEventElapsedTime(&key_ms,e0,e1));key_ms/=7.f;
        auto launch=[&](){
            if(!k::qsa_block_scores_two_pass(dp,dd,dq,dt,nq,nq_cap,max_blocks,s,two,scratch,sbytes,nullptr,active))std::exit(3);
            k::qsa_block_topk(two,dt,nq,max_blocks,cap,s,two_ids,nullptr,active);
        };
        ck(cudaMemset(two,0x3e,n_sc*4));ck(cudaMemset(two_ids,0xee,n_id*4));
        unsigned long long st[tp::kStatCount]; k::qsa_two_pass_stats(st,true,nullptr);
        launch();
        k::qsa_two_pass_check(two,two_ids,ref,ref_ids,dt,nq,nq_cap,max_blocks,cap,scratch,nullptr);
        ck(cudaDeviceSynchronize());
        if(!k::qsa_two_pass_stats(st,true,nullptr))return false;
        ck(cudaMemcpy(b.data(),two_ids,n_id*4,cudaMemcpyDeviceToHost));
        int64_t diff=0,compared=0;
        for(int64_t i=0;i<nq;++i){
            int64_t w=std::min<int64_t>(steps[i*k::kStepCount+k::kStepNKv],steps[i*k::kStepCount+k::kStepWidth]);
            compared+=w;
            if(!std::equal(a.begin()+i*cap,a.begin()+i*cap+w,b.begin()+i*cap))++diff;
        }
        bool ok=diff==0 && st[tp::kChkIdQueries]==0 && st[tp::kChkRescoredDiff]==0 && st[tp::kChkKeptOut]==0 && st[tp::kChkQueries]==(unsigned long long)nq;
        printf("PARITY ctx=%lld q=%lld kind=%d tiles=%d arm=%d pass=%d ids=%lld rescore=%llu kept=%llu\n",(long long)c.ctx,(long long)nq,(int)c.kind,ntiles,arm,(int)ok,(long long)compared,st[tp::kChkRescored],st[tp::kChkKept]);fflush(stdout);
        if(!ok)return false;
        if(c.time){
            launch();ck(cudaDeviceSynchronize());
            std::vector<float> times;
            for(int j=0;j<7;++j){
                ck(cudaEventRecord(e0));
                for(int r=0;r<3;++r)launch();
                ck(cudaEventRecord(e1));ck(cudaEventSynchronize(e1));float ms;ck(cudaEventElapsedTime(&ms,e0,e1));times.push_back(ms/3.f);
            }
            std::sort(times.begin(),times.end());
            printf("TIMING ctx=%lld q=%lld kind=%d tiles=%d arm=%d ms=%.8f min=%.8f max=%.8f key_ms=%.8f\n",(long long)c.ctx,(long long)nq,(int)c.kind,ntiles,arm,times[3],times.front(),times.back(),key_ms);fflush(stdout);
        }
    }
    ck(cudaEventDestroy(e0));ck(cudaEventDestroy(e1));
    ck(cudaFree(dp)); ck(cudaFree(dd)); ck(cudaFree(dq)); ck(cudaFree(dt)); ck(cudaFree(ref)); ck(cudaFree(two));
    ck(cudaFree(ref_ids)); ck(cudaFree(two_ids)); ck(cudaFree(scratch));
    return ok_all;
}
}  // namespace

int main() {
#if defined(STRATA_USE_HIP) || defined(STRATA_HIP_GFX906)
    // AMD: the two-pass scorer is CUDA-only (qsa_select.cu builds stubs under HIP), so the engine keeps today's scorer
    std::puts("SKIP: the two-pass scorer is CUDA-only");
    return 77;
#endif
#if defined(_WIN32)
    if (std::getenv("STRATA_SELECT_TWO_PASS") == nullptr) _putenv_s("STRATA_SELECT_TWO_PASS", "1");
#else
    setenv("STRATA_SELECT_TWO_PASS", "1", 0);   // read once, at the first call
#endif
    int devices = 0;
    if (cudaGetDeviceCount(&devices) != cudaSuccess || devices == 0) {
        std::puts("SKIP: no CUDA device");
        return 77;
    }
    if (!k::qsa_two_pass_on()) {
        std::puts("FAIL: STRATA_SELECT_TWO_PASS is set to something other than 1");
        return 1;
    }
    const Case cases[] = {
        {16385,37,kNormal,false},{20481,256,kSmall,false},
        {32768,256,kIndexer,true},{32768,256,kNormal,true},
        {50000,200,kNear,false},{65536,256,kDup,true},
        {131072,256,kIndexer,true},{131075,129,kNormal,false},
        {260003,256,kIndexer,true},{260003,256,kNormal,true},
        {262144,256,kWide,false},{262144,256,kDup,true},
    };
    bool all = true;
    for(const Case& c:cases) all=run(c,65538)&&all;
    if (!all) {
        std::puts("FAIL: the two-pass selection differs from the 3xTF32 scorer's");
        return 1;
    }
    std::puts("PASS: two-pass ids identical to the 3xTF32 scorer's, scored-again blocks bitwise, kept blocks inside the bound");
    return 0;
}
