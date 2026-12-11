#include <stdio.h>
#include <cuda_runtime.h>
#include <time.h>

#define NELT (128*1024*1024)          // 128M floats = 512 MB
#define NBYTES ((size_t)NELT*sizeof(float))
#define REPS 20

static double now_s(void){
    struct timespec ts; clock_gettime(CLOCK_MONOTONIC,&ts);
    return ts.tv_sec + 1e-9*ts.tv_nsec;
}

// P2P path: enable peer access, cudaMemcpyPeer GPU0->GPU1
static double bw_p2p(void){
    float *d0,*d1;
    cudaSetDevice(0); cudaMalloc(&d0,NBYTES); cudaMemset(d0,1,NBYTES);
    cudaSetDevice(1); cudaMalloc(&d1,NBYTES);
    cudaSetDevice(1); cudaDeviceEnablePeerAccess(0,0);
    cudaSetDevice(1);
    cudaMemcpyPeer(d1,1,d0,0,NBYTES); cudaDeviceSynchronize();
    double t0=now_s();
    for(int r=0;r<REPS;r++) cudaMemcpyPeer(d1,1,d0,0,NBYTES);
    cudaDeviceSynchronize();
    double dt=now_s()-t0;
    cudaSetDevice(1); cudaDeviceDisablePeerAccess(0);
    cudaSetDevice(0); cudaFree(d0); cudaSetDevice(1); cudaFree(d1);
    return (double)NBYTES*REPS/dt/1e9;
}

// Host-staging path (what happens WITHOUT P2P): pinned host buffer, D2H then H2D
static double bw_staging(void){
    float *d0,*d1,*host;
    cudaSetDevice(0); cudaMalloc(&d0,NBYTES); cudaMemset(d0,1,NBYTES);
    cudaSetDevice(1); cudaMalloc(&d1,NBYTES);
    cudaSetDevice(0); cudaMallocHost(&host,NBYTES);
    cudaSetDevice(1); cudaStream_t s; cudaStreamCreate(&s);
    // warmup
    cudaMemcpyAsync(host,d0,NBYTES,cudaMemcpyDeviceToHost,0); cudaDeviceSynchronize();
    cudaMemcpyAsync(d1,host,NBYTES,cudaMemcpyHostToDevice,1); cudaDeviceSynchronize();
    double t0=now_s();
    for(int r=0;r<REPS;r++){
        cudaSetDevice(0); cudaMemcpyAsync(host,d0,NBYTES,cudaMemcpyDeviceToHost,s); cudaStreamSynchronize(s);
        cudaSetDevice(1); cudaMemcpyAsync(d1,host,NBYTES,cudaMemcpyHostToDevice,s); cudaStreamSynchronize(s);
    }
    cudaDeviceSynchronize();
    double dt=now_s()-t0;
    cudaFreeHost(host);
    cudaSetDevice(0); cudaFree(d0); cudaSetDevice(1); cudaFree(d1);
    // each rep moves NBYTES out + NBYTES in; count one-direction throughput
    return (double)NBYTES*REPS/dt/1e9;
}

int main(){
    int n=0; cudaGetDeviceCount(&n);
    printf("device_count: %d\n", n);
    if(n<2){ printf("need >=2 GPUs\n"); return 1; }
    double p2p=bw_p2p();
    printf("P2P (cudaMemcpyPeer, peer enabled)  GPU0->GPU1: %.1f GB/s\n", p2p);
    double stg=bw_staging();
    printf("Host-staging (D2H+H2D, no P2P)      GPU0->GPU1: %.1f GB/s\n", stg);
    printf("P2P vs staging speedup: %.2fx\n", p2p/stg);
    return 0;
}