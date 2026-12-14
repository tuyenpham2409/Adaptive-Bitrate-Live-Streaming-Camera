// abr_pipeline_v4.cpp - SystemC model of the week-5 GStreamer (Level-3) pipeline, week 6.
//
// Why a v4?  Week-5 board test T30 showed 13 stalls in the 700 kbit/s step although the 360p
// rendition is "500 kb/s video + 128 kb/s audio = 628 kb/s" and its BANDWIDTH is 691 kb/s.
// The week-5 pipeline writes MPEG-TS segments (hlssink2) instead of the fMP4 segments of
// weeks 2-4, and MPEG-TS adds a per-packet and per-PES overhead that v3 did not model.
// v4 keeps the v3 structure (camera -> shared HW H.264 encoder -> segmenter) and adds:
//   * a frame-size model of the encoder (one IDR frame per GOP, P frames in between)
//   * a muxer module that packs every video and audio access unit into PES and 188-byte
//     TS packets exactly as an MPEG-TS muxer does (4-byte TS header, PES header with PTS,
//     AUD + SPS/PPS, adaptation-field stuffing of the last packet, PCR every 40 ms,
//     PAT/PMT every 100 ms), or into fMP4 (moof/trun per segment, mdat) for comparison
//   * one shared AAC encoder (week 5: avenc_aac once, tee to the three muxers)
//   * a link module that downloads every 1-s segment through the tc steps of T30
//     (rate x 0.95 = measured tbf efficiency, see models/abr_sim.py LINK_EFF)
//
// Outputs one CSV row per (ladder, container, rendition): payload rate, rate on the wire,
// overhead, segment size p50/p95 and, for each tc step, the fraction of the segment time
// the download takes (>= 1.0 means the player cannot keep up -> stalls).
//
// Build : g++ -std=c++17 -O2 -I$SYSTEMC/include abr_pipeline_v4.cpp -L$SYSTEMC/lib -lsystemc -o abr_pipeline_v4
// Run   : ./abr_pipeline_v4 --name W5 --ladder w5 --mux ts   [--dur 60] [--idr 4] [--abr 128] [--sdt 0]
#include <systemc>
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <random>
#include <string>
#include <vector>
#include <ostream>
using namespace sc_core;

struct Rend { std::string name; int w, h; double vkbps; };
struct Frame { int id; double t_cap; };
struct Au { int r; int id; bool idr; long bytes; double t; };          // encoded video access unit
inline std::ostream& operator<<(std::ostream& o, const Frame& f) { return o << "frame " << f.id; }
inline std::ostream& operator<<(std::ostream& o, const Au& a) { return o << "au r" << a.r << " f" << a.id; }

struct Ctx {
    std::string name = "S", ladder = "w5", mux = "ts";
    double fps = 30.0, seg = 1.0, enc_mpx = 62.2, dur = 60.0, idr_ratio = 4.0, akbps = 128.0;
    double pat_ms = 100.0, pcr_ms = 40.0, link_eff = 0.95;
    int sdt = 0, gop = 30, fifo = 8;
    std::vector<Rend> L;
    long produced = 0, dropped = 0; double busy = 0;
    std::vector<std::vector<long>> seg_bytes;      // [rendition][segment] bytes on disk
    std::vector<long> payload;                     // [rendition] elementary-stream bytes (video+audio)
    long audio_aus = 0;
} G;
static double now_s() { return sc_time_stamp().to_seconds(); }

SC_MODULE(Camera) {                     // UVC webcam, MJPEG 30 fps (decoded by v4l2jpegdec in HW)
    sc_fifo<Frame>* out;
    SC_CTOR(Camera) { SC_THREAD(run); }
    void run() {
        for (int i = 0; now_s() < G.dur; ++i) {
            wait(sc_time(1.0 / G.fps, SC_SEC)); ++G.produced;
            if (!out->nb_write(Frame{i, now_s()})) ++G.dropped;
        }
    }
};

SC_MODULE(HwEncoder) {                  // bcm2835-codec H.264: one block shared by the 3 v4l2h264enc
    sc_fifo<Frame>* in; sc_fifo<Au>* out;
    std::mt19937 rng{7};
    SC_CTOR(HwEncoder) { SC_THREAD(run); }
    void run() {
        std::lognormal_distribution<double> noise(0.0, 0.10);
        while (true) {
            Frame f = in->read();
            bool idr = (f.id % G.gop) == 0;
            for (size_t r = 0; r < G.L.size(); ++r) {
                double t = (double)G.L[r].w * G.L[r].h / (G.enc_mpx * 1e6);
                wait(sc_time(t, SC_SEC)); G.busy += t;
                // rate control keeps the GOP average at the target: IDR = idr_ratio x P
                double avg = G.L[r].vkbps * 1000.0 / 8.0 / G.fps;
                double p = avg * G.gop / (G.idr_ratio + G.gop - 1);
                double b = idr ? G.idr_ratio * p : p * noise(rng);
                out->write(Au{(int)r, f.id, idr, std::lround(b), f.t_cap});
            }
        }
    }
};

// ---- container overhead -------------------------------------------------------------------
static long ts_packets(long pes_bytes, bool pcr) {      // packets for one PES (+PCR adaptation field)
    long need = pes_bytes + (pcr ? 8 : 0);               // adaptation field: length+flags+6 PCR bytes
    return (need + 183) / 184;                           // 184 payload bytes per 188-byte packet
}
struct Muxer {                                           // one per rendition
    int r; double seg_start = 0; long bytes = 0, segs = 0; double next_psi = 0, next_pcr = 0;
    void psi(double t) {                                 // PAT + PMT (+SDT) every pat_ms
        while (t >= next_psi) { bytes += 188L * (2 + G.sdt); next_psi += G.pat_ms / 1000.0; }
    }
    void video(const Au& a) {
        long es = a.bytes + 6 /*AUD*/ + (a.idr ? 28 : 0) /*SPS+PPS repeated before IDR*/;
        G.payload[r] += a.bytes;
        if (G.mux == "ts") {
            psi(a.t);
            bool pcr = a.t >= next_pcr; if (pcr) next_pcr = a.t + G.pcr_ms / 1000.0;
            bytes += 188L * ts_packets(es + 14 /*PES hdr + PTS*/, pcr);
        } else {
            bytes += es + 16;                              // mdat data + trun entry (size,dur,flags,cto)
        }
    }
    void audio(long au, double t) {                       // one ADTS AAC frame (1024 samples)
        G.payload[r] += au;
        if (G.mux == "ts") { psi(t); bytes += 188L * ts_packets(au + 7 /*ADTS*/ + 14, false); }
        else bytes += au + 8;                              // mdat data + trun entry (size,dur)
    }
    void close() {
        if (G.mux != "ts") bytes += 8 /*mdat hdr*/ + 2 * 60 /*moof,mfhd,traf,tfhd,tfdt,trun hdrs*/;
        G.seg_bytes[r].push_back(bytes); bytes = 0; ++segs;
    }
};

SC_MODULE(Segmenter) {                  // hlssink2 (TS) or hlssink3 (fMP4): cut at every IDR
    sc_fifo<Au>* in;
    std::vector<Muxer> mx;
    SC_CTOR(Segmenter) { SC_THREAD(run); }
    void run() {
        for (size_t r = 0; r < G.L.size(); ++r) { Muxer m; m.r = (int)r; mx.push_back(m); }
        const double aac_dt = 1024.0 / 48000.0;
        const long aac_b = std::lround(G.akbps * 1000.0 / 8.0 * aac_dt);
        double next_aac = 0;
        while (true) {
            Au a = in->read();
            if (a.idr && a.id > 0) mx[a.r].close();
            if (a.r == 0)                                   // shared AAC: same frames into every muxer
                while (next_aac <= a.t) { for (auto& m : mx) m.audio(aac_b, next_aac); next_aac += aac_dt; ++G.audio_aus; }
            mx[a.r].video(a);
        }
    }
};

int sc_main(int argc, char** argv) {
    for (int i = 1; i + 1 < argc; i += 2) {
        std::string k = argv[i], v = argv[i + 1];
        if (k == "--name") G.name = v; else if (k == "--ladder") G.ladder = v; else if (k == "--mux") G.mux = v;
        else if (k == "--dur") G.dur = atof(v.c_str()); else if (k == "--idr") G.idr_ratio = atof(v.c_str());
        else if (k == "--abr") G.akbps = atof(v.c_str()); else if (k == "--sdt") G.sdt = atoi(v.c_str());
    }
    if (G.ladder == "w5")         G.L = {{"720p", 1280, 720, 2500}, {"540p", 960, 540, 1200}, {"360p", 640, 360, 500}};
    else if (G.ladder == "w6")    G.L = {{"720p", 1280, 720, 2500}, {"540p", 960, 540, 1200}, {"360p", 640, 360, 400}};
    else if (G.ladder == "w6_350")G.L = {{"720p", 1280, 720, 2500}, {"540p", 960, 540, 1200}, {"360p", 640, 360, 350}};
    else if (G.ladder == "w6_240")G.L = {{"720p", 1280, 720, 2500}, {"540p", 960, 540, 1200}, {"360p", 640, 360, 500}, {"240p", 426, 240, 250}};
    else if (G.ladder == "single")G.L = {{"720p", 1280, 720, 2500}};
    G.seg_bytes.assign(G.L.size(), {}); G.payload.assign(G.L.size(), 0);

    sc_fifo<Frame> cam2enc(G.fifo); sc_fifo<Au> enc2seg(1 << 20);
    Camera cam("cam"); HwEncoder enc("enc"); Segmenter seg("seg");
    cam.out = &cam2enc; enc.in = &cam2enc; enc.out = &enc2seg; seg.in = &enc2seg;
    sc_start(sc_time(G.dur + 0.5, SC_SEC));

    double px = 0; for (auto& r : G.L) px += (double)r.w * r.h;
    double enc_load = 100.0 * px * G.fps / (G.enc_mpx * 1e6);
    const double steps[] = {5000, 2500, 1200, 700};          // tc steps of T15/T30 (kbit/s)
    for (size_t r = 0; r < G.L.size(); ++r) {
        auto v = G.seg_bytes[r]; if (v.size() > 1) v.erase(v.begin());   // drop the partial first one
        std::sort(v.begin(), v.end());
        double mean = 0; for (long b : v) mean += b; mean /= v.size();
        double wire = mean * 8.0 / G.seg / 1000.0;                       // kbit/s of segment data
        double pay = G.payload[r] * 8.0 / (G.produced / G.fps) / 1000.0;   // elementary streams (video+audio)
        long p50 = v[v.size() / 2], p95 = v[std::min(v.size() - 1, (size_t)std::lround(0.95 * (v.size() - 1)))];
        std::printf("%s,%s,%s,%s,%.0f,%.1f,%ld,%.1f,%.1f,%.1f,%ld,%ld", G.name.c_str(), G.ladder.c_str(), G.mux.c_str(),
                    G.L[r].name.c_str(), G.L[r].vkbps, enc_load, G.dropped, pay, wire, 100.0 * (wire / pay - 1.0), p50, p95);
        for (double s : steps) std::printf(",%.2f", wire / (s * G.link_eff));   // download time / segment time
        std::printf("\n");
    }
    return 0;
}
