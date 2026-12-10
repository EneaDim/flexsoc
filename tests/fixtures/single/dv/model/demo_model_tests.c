#include "demo_model.h"
#include "scenarios.h"
#include <stdio.h>
#include <inttypes.h>
int main(void) {
    DemoModel m; int32_t taps[8]={32768,-16384,8192};
    demo_reset(&m,taps,false);
    if(demo_compute(&m,16384)!=8192||demo_compute(&m,0)!=-4096||demo_compute(&m,0)!=2048) return 1;
    printf("PASS %s\n",SCENARIOS[0]);
    int32_t init[8]={65536};demo_reset(&m,init,true);
    FILE *f=fopen("known_vectors.csv","r");if(!f)return 1;
    int x,y,expected[8],count=0;
    while(fscanf(f,"%d,%d,%d,%d,%d,%d,%d,%d,%d,%d",&x,&y,&expected[0],&expected[1],&expected[2],&expected[3],&expected[4],&expected[5],&expected[6],&expected[7])==10){
        if(demo_compute(&m,(int16_t)x)!=y){fclose(f);return 1;}
        for(unsigned k=0;k<8;++k)if(m.taps[k]!=expected[k]){fclose(f);return 1;}
        ++count;
    }
    fclose(f);if(count!=1024)return 1;printf("PASS %s\n",SCENARIOS[1]);return 0;
}
