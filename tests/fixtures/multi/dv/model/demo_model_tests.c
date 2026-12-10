#include "demo_model.h"
#include "scenarios.h"
#include <stdio.h>
#include <inttypes.h>
int main(void) {
    DemoModel m;DemoIQ out;int count=0;
    demo_reset(&m,false,INT64_C(1)<<19);
    for(int n=0;n<19;++n)if(demo_compute(&m,(DemoIQ){(int16_t)(2*n),(int16_t)(-4*n)},&out)){
        if(out.i!=1+8*count||out.q!=-2-16*count)return 1;
        ++count;
    }
    if(count!=5)return 1;
    printf("PASS %s\n",SCENARIOS[0]);demo_reset(&m,true,0);
    FILE *f=fopen("known_vectors.csv","r");if(!f)return 1;
    int i,q,valid,yi,yq;int64_t integral,error;count=0;
    while(fscanf(f,"%d,%d,%d,%d,%d,%" SCNd64 ",%" SCNd64,&i,&q,&valid,&yi,&yq,&integral,&error)==7){
        bool v=demo_compute(&m,(DemoIQ){(int16_t)i,(int16_t)q},&out);
        if(v!=!!valid||(v&&(out.i!=yi||out.q!=yq))||m.integral!=integral||m.error!=error){fclose(f);return 1;}
        ++count;
    }
    fclose(f);if(count!=1024)return 1;printf("PASS %s\n",SCENARIOS[1]);return 0;
}
