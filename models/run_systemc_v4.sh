#!/bin/bash
# Week 6: build the SystemC v4 model and run the container/ladder scenarios -> results/week6/systemc_v4.csv
# SYSTEMC=/path/to/systemc (default /opt/systemc; SystemC 2.3.4 from accellera-official/systemc)
set -e
cd "$(dirname "$0")"; SC=${SYSTEMC:-/opt/systemc}; OUT=../results/week6; mkdir -p "$OUT"
g++ -std=c++17 -O2 -I"$SC/include" abr_pipeline_v4.cpp -L"$SC/lib" -Wl,-rpath,"$SC/lib" -lsystemc -o abr_pipeline_v4
H="scenario,ladder,mux,rendition,video_kbps,enc_load_pct,dropped,payload_kbps,segment_kbps,overhead_pct,seg_p50_B,seg_p95_B,util_5000,util_2500,util_1200,util_700"
{
echo "$H"
./abr_pipeline_v4 --name W5_ts       --ladder w5     --mux ts
./abr_pipeline_v4 --name W5_ts_sdt   --ladder w5     --mux ts --sdt 1
./abr_pipeline_v4 --name W5_fmp4     --ladder w5     --mux fmp4
./abr_pipeline_v4 --name W6_ts_400k  --ladder w6     --mux ts
./abr_pipeline_v4 --name W6_ts_400k_sdt --ladder w6 --mux ts --sdt 1
./abr_pipeline_v4 --name W6_ts_350k  --ladder w6_350 --mux ts
./abr_pipeline_v4 --name W6_ts_240p  --ladder w6_240 --mux ts
./abr_pipeline_v4 --name W5_ts_aac64 --ladder w5     --mux ts --abr 64
./abr_pipeline_v4 --name Single_ts   --ladder single --mux ts
} 2>/dev/null | grep -E '^(scenario|W[0-9]|Single)' > "$OUT/systemc_v4.csv"
python3 -c "import pandas as p,sys;print(p.read_csv(sys.argv[1]).to_string(index=False))" "$OUT/systemc_v4.csv"
