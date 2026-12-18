"""Unit tests for the stream-layout classifier, the single-screen face tracker and caption coverage.
Run:  python tests/test_layout.py [--slow]     (--slow also runs whisper for the caption-coverage test)
Fixtures (tests/samples) are short 640p excerpts: a Kai Cenat Twitch clip (single camera scene), three gaming streams with a facecam overlay
(WoW, Counter-Strike, GTA) and an xQc "Just Chatting" reaction stream."""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import numpy as np
import editkit as E
import engine
import streamlayout as SL

S = HERE / "samples"
FF = E.find_ffmpeg()
passed = failed = 0


def check(name, cond, extra=""):
    global passed, failed
    if cond:
        passed += 1
        print("PASS", name)
    else:
        failed += 1
        print("FAIL", name, extra)


def ff(*a):
    subprocess.run([FF, "-v", "error", "-y", *map(str, a)], check=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


# ---- metadata prior
check("meta: Just Chatting -> single", SL.meta_prior(["Just Chatting"])[0] == "single")
check("meta: IRL -> single", SL.meta_prior(["IRL"])[0] == "single")
check("meta: Fortnite -> gaming", SL.meta_prior(["Fortnite"])[0] == "gaming")
check("meta: generic YouTube category ignored", SL.meta_prior(["Entertainment"])[0] is None)
check("meta: nothing -> None", SL.meta_prior(None, "")[0] is None)

# ---- classifier on real fixtures
r = SL.classify(S / "kai_single.mp4", categories=["Fortnite"])       # Twitch says Fortnite, the picture is ONE camera scene
check("Kai Twitch clip (category Fortnite) -> single", r["stream_layout"] == "single", r["reasons"])
check("Kai: reason says metadata was overruled by the picture", any("no facecam-plus-gameplay evidence" in x for x in r["reasons"]))
check("Kai: face is large + central", r["face"] and r["face"]["w"] > 0.1 and 0.3 < r["face"]["cx"] < 0.7, r["face"])
for n, nm in ((1, "WoW"), (3, "Counter-Strike"), (4, "GTA")):
    r = SL.classify(S / f"gaming_s{n}.mp4", categories=[{1: "World of Warcraft", 3: "Counter-Strike", 4: "Grand Theft Auto VI"}[n]])
    check(f"gaming stream ({nm}) -> gaming split", r["stream_layout"] == "gaming" and r["facecam"], r["reasons"])
    if r["facecam"]:
        fc = r["facecam"]
        check(f"gaming stream ({nm}): facecam box is small (<45% wide)", fc["w"] < 0.45, fc)
r = SL.classify(S / "chatting_s6.mp4", categories=["Just Chatting"])
check("Just Chatting stream, one big camera -> single", r["stream_layout"] == "single", r["reasons"])
# category alone never creates a split
r = SL.classify(S / "kai_single.mp4", categories=["Valorant"])
check("a game category without a facecam box stays single", r["stream_layout"] == "single")
# the picture beats a 'single' category when there is a clear facecam box
r = SL.classify(S / "gaming_s3.mp4", categories=["Just Chatting"])
check("clear facecam over gameplay beats a Just Chatting category", r["stream_layout"] == "gaming", r["reasons"])

# ---- synthetic: facecam composited over moving gameplay-like content (gaming) vs plain camera (single)
with tempfile.TemporaryDirectory() as td:
    td = Path(td)
    ff("-f", "lavfi", "-i", "mandelbrot=size=640x360:rate=30", "-i", S / "kai_single.mp4", "-filter_complex",
       "[1:v]scale=200:-2[c];[0:v][c]overlay=10:H-h-10:shortest=1,format=yuv420p[v]", "-map", "[v]", "-t", "10", "-c:v", "libx264", "-crf", "26", td / "synth_gaming.mp4")
    r = SL.classify(td / "synth_gaming.mp4", categories=["Minecraft"])
    check("synthetic facecam-over-gameplay -> gaming", r["stream_layout"] == "gaming", r["reasons"])
    # ---- tracker
    from_kai = {"src": str(S / "kai_single.mp4"), "probe": E.probe(S / "kai_single.mp4")}
    tp = engine.track_plan(from_kai, 0.5, 11.0)
    st = tp["stats"]
    check("track: single person -> tracked crop (not a split, not fill)", tp["mode"] == "track", tp["note"])
    check("track: face cut/out of frame in < 10% of frames", st.get("out_ratio", 1) < 0.10, st)
    check("track: smooth (mean speed < 40 px/s on a 640px source)", st.get("jitter_px_per_s", 999) < 40, st)
    xs = [x for _, x in tp["xs"]]
    check("track: crop stays inside the frame", min(xs) >= 0 and max(xs) + tp["cw"] <= from_kai["probe"]["w"], (min(xs), max(xs)))
    expr = engine._x_expr(tp["xs"])
    ff("-i", S / "kai_single.mp4", "-t", "3", "-vf", f"crop={tp['cw']}:{tp['ch']}:'{expr}':0,scale=1080:1920,format=yuv420p", td / "t.mp4")
    pr = E.probe(td / "t.mp4")
    check("track: ffmpeg crop expression renders a 1080x1920 clip", (pr["w"], pr["h"]) == (1080, 1920), pr)
    # two people (head crops of the Kai clip) far apart: a tight 9:16 crop would cut one off -> blurred fill of the whole frame
    def two_people(x1, x2, name):
        ff("-i", S / "kai_single.mp4", "-filter_complex",
           "[0:v]crop=iw*0.42:ih*0.66:iw*0.31:ih*0.27,scale=130:-2,split=2[a][b];color=c=0x203040:s=640x360:r=30[bg];"
           f"[bg][a]overlay={x1}:90:shortest=1[x];[x][b]overlay={x2}:90:shortest=1,format=yuv420p[v]",
           "-map", "[v]", "-t", "8", "-c:v", "libx264", "-crf", "24", td / name)
        return {"src": str(td / name), "probe": E.probe(td / name)}
    far = two_people(40, 470, "two_far.mp4")
    tp2 = engine.track_plan(far, 0.5, 7.5)
    check("track: two people too far apart for a 9:16 crop -> blurred fill", tp2["mode"] == "fill", (tp2["mode"], tp2["note"]))
    near = two_people(225, 330, "two_near.mp4")
    tp3 = engine.track_plan(near, 0.5, 7.5)
    check("track: two people close together stay in one tracked crop", tp3["mode"] == "track", (tp3["mode"], tp3["note"], tp3["stats"]))

# ---- very short sources (shorter than the smoothing window) must not crash the scorer
for secs in (5, 13, 14.6, 40):
    n_ = int(secs * 2)
    try:
        sc_ = engine._curve_score(np.random.RandomState(1).randn(n_) * 5 - 30, np.abs(np.random.RandomState(2).randn(int(secs * 2))), secs, (0.4, 0.2, 0.4))
        check(f"scoring a {secs}s source works", len(sc_) == int(np.ceil(secs)) + 1, len(sc_))
    except Exception as ex:
        check(f"scoring a {secs}s source works", False, ex)

# ---- dead air + caption coverage helpers
an = {"db": [-20] * 10 + [-70] * 8 + [-20] * 10}
check("dead air: 4 s silence detected", abs(engine.dead_air_seconds(an, 0, 14) - 4.0) < 0.01, engine.dead_air_seconds(an, 0, 14))
check("dead air: short pauses (<1.6 s) ignored", engine.dead_air_seconds({"db": [-20, -70, -70, -20] * 5}, 0, 10) == 0.0)
if "--slow" in sys.argv:
    words, rep = engine.ensure_caption_coverage(S / "kai_single.mp4", [], say=print)
    check("coverage: captions missing entirely -> speech re-transcribed and added", rep["added_words"] > 3 and rep["uncaptioned_speech_s"] <= 2.0, rep)
    words2, rep2 = engine.ensure_caption_coverage(S / "kai_single.mp4", words, say=print)
    check("coverage: fully captioned clip passes with nothing added", rep2["added_words"] == 0 and rep2["ok"], rep2)

print(f"\n{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
