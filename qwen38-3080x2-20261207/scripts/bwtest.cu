// bwtest.cu — PCIe H2D/D2H bandwidth, P2P access check, sustained load. RTX 3080 lab (CT128).
// Own diagnostic code. Compile: nvcc -O2 -arch=sm_86 bwtest.cu -o bwtest
#include <cstdio>
#include <cstdlib>
#include <ctime>
#include <cuda_runtime.h>

#define CK(x) do{ cudaError_t ec_=(x); if(ec_!=cudaSuccess){ printf("CUDA error %s:%d: %s\n",__FILE__,__LINE__,cudaGetErrorString(ec_)); exit(1);} }while(0)

#define TIME(label,call) \
  CK(cudaEventRecord(evs)); \
  for(int i=0;i<ITERS;++i){call;} \
  CK(cudaEventRecord(eve)); \
  CK(cudaEventSynchronize(eve)); \
  { float ms_; CK(cudaEventElapsedTime(&ms_,evs,eve)); printf("%-12s %.2f GB/s\n",label,(double)bytes*ITERS/ms_/1e6); }

int main(int argc,char**argv){
  int load_sec=(argc>1)?atoi(argv[1]):0;
  const size_t bytes=(size_t)256<<20;   // 256 MB per copy
  const int ITERS=20;
  int ndev=0; CK(cudaGetDeviceCount(&ndev));
  printf("=== CUDA devices: %d ===\n",ndev);
  cudaDeviceProp pr;
  for(int d=0;d<ndev&&d<2;++d){
    CK(cudaGetDeviceProperties(&pr,d));
    printf("dev%d %s SMs=%d mem=%.1fGB cc=%d.%d\n",
      d,pr.name,pr.multiProcessorCount,pr.totalGlobalMem/1e9,pr.major,pr.minor);
  }
  int can01=0,can10=0;
  if(ndev>=2){
    cudaDeviceCanAccessPeer(&can01,0,1);
    cudaDeviceCanAccessPeer(&can10,1,0);
    printf("=== P2P access 0->1=%d 1->0=%d ===\n",can01,can10);
  }
  float *hp,*hpage,*d0;
  CK(cudaMallocHost(&hp,bytes));
  hpage=(float*)malloc(bytes);
  if(!hpage){printf("malloc fail\n");return 1;}
  CK(cudaSetDevice(0));
  CK(cudaMalloc(&d0,bytes));
  cudaEvent_t evs,eve; CK(cudaEventCreate(&evs)); CK(cudaEventCreate(&eve));
  // warmup
  CK(cudaMemcpy(d0,hp,bytes,cudaMemcpyHostToDevice));
  CK(cudaDeviceSynchronize());
  TIME("H2D pinned",cudaMemcpy(d0,hp,bytes,cudaMemcpyHostToDevice));
  TIME("D2H pinned",cudaMemcpy(hp,d0,bytes,cudaMemcpyDeviceToHost));
  TIME("H2D pagebl",cudaMemcpy(d0,hpage,bytes,cudaMemcpyHostToDevice));
  if(load_sec>0){
    printf("=== sustained H2D load %ds (watch PCIe link gen under load) ===\n",load_sec);
    time_t start=time(NULL);
    while(time(NULL)-start<load_sec){
      for(int i=0;i<20;++i) cudaMemcpy(d0,hp,bytes,cudaMemcpyHostToDevice);
      CK(cudaDeviceSynchronize());
    }
    printf("=== load done ===\n");
  }
  printf("=== bwtest complete ===\n");
  return 0;
}