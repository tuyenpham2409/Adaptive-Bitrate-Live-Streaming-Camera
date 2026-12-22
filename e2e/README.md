# End-to-end test of the web page without the Pi

Runs the real `web/index.html` (hls.js + `hybrid_abr.js`) in headless Chrome against a synthetic live HLS stream
(3 renditions, fMP4, 1 s segments, same BANDWIDTH values as the Pi) through a rate-limited server.
It checks that the controller integrates with hls.js and compares the default ABR with the Hybrid ABR.
It does NOT replace the measurement on the Pi (different encoder, no Wi-Fi).

    npm pack hls.js@1 && tar xzf hls.js-*.tgz            # gives package/dist/hls.min.js
    ./gen_live.sh /tmp/live &                             # needs ffmpeg with libx264
    python3 serve.py /tmp/live ../web 8099 &              # /__rate?kbps=N sets the link rate
    HLSJS=package/dist/hls.min.js python3 run_e2e.py default ../data/week4/e2e_default.csv 20
    HLSJS=package/dist/hls.min.js python3 run_e2e.py custom  ../data/week4/e2e_custom.csv 20

Needs `pip install playwright` and Google Chrome (path in `run_e2e.py`).

Week 7: `app.js` keeps its log in a closure, so `run_e2e.py` now reads it from `window.abrLog` (one line added to `app.js`). The script itself has not been run since week 5 (no Playwright or Chrome on the machine used for the audit), so treat it as untested.

Week 7, several players (T61, T62): `serve_perclient.py` is `serve.py` with one rate limiter per link, and `viewers.html` puts three real players
(the page of `web/`) side by side and prints, every 5 s, what each one did from its 30th second on (levels, switches, stalls, minimum buffer,
mean bandwidth estimate). It runs on a laptop with the synthetic stream; it is not the Pi and the limiter is a constant rate without loss.

    ./gen_live.sh /tmp/live &
    python3 serve_perclient.py /tmp/live ../web 8099 &
    # T61, one shared link: the three players compete for it
    curl "localhost:8099/__rate?kbps=6600"                  # then open http://localhost:8099/__e2e/viewers.html?mode=shared&cap=6600
    # T62, one link each: c1, c2, c3 are separate limiters
    for c in "c1 1000" "c2 2200" "c3 6000"; do set -- $c; curl "localhost:8099/__rate?client=$1&kbps=$2"; done
    # open http://localhost:8099/__e2e/viewers.html?mode=perclient ; later swap two links to watch only those two players react:
    curl "localhost:8099/__rate?client=c1&kbps=6000"; curl "localhost:8099/__rate?client=c3&kbps=1000"

Results: `results/week7/t61_t62_several_players.csv` and final report Section 4.9. (`serve.py` sends `.css` as `application/octet-stream`, so a page opened through it has no style; `serve_perclient.py` does not.)
