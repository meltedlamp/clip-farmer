"""A brand-new profile must get the same behaviour as the owner: all fixes live in shared code + global defaults.
Creates a temporary profile, checks defaults / built-in lessons / router, optionally runs a real clip job as that profile, then deletes it."""
import json, os, shutil, subprocess, sys, time
from datetime import datetime
from pathlib import Path
HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
import appcore, profiles, learn, intent, worker, streamlayout
NAME, PW = "zz_tmp_layout", "Tmp-Pass-48151623!"
ok = bad = 0
def check(name, cond, extra=""):
    global ok, bad
    print(("PASS " if cond else "FAIL ") + name, "" if cond else extra); ok += cond; bad += (not cond)

try:
    try: profiles.delete_user(NAME, PW)
    except Exception: pass
    profiles.create_user(NAME, PW)
    u = profiles.User(NAME)
    P = appcore.paths(u)
    st = appcore.get_settings(u)
    check("new profile: watermark off by default", st["watermark_on"] is False and st["watermark_text"] == "", (st["watermark_on"], st["watermark_text"]))
    check("new profile: same defaults as the global DEFAULTS", all(st[k] == appcore.DEFAULTS[k] for k in ("watermark_on", "watermark_text", "captions", "hook", "censor") if k in appcore.DEFAULTS))
    check("owner profile: watermark off too (no owner-only override left)", not {"watermark_on", "watermark_text"} & set(appcore.OWNER_DEFAULTS))
    ls = learn.lessons(P)
    ids = {l["id"] for l in ls}
    check("new profile: built-in lessons present (stream layouts + captions)", {"builtin:stream_layouts", "builtin:captions_everything"} <= ids, ids)
    check("new profile: built-in lessons are active", all(l["active"] for l in ls if l["id"].startswith("builtin:")))
    txt = " ".join(l["text"] for l in ls if l["id"] == "builtin:stream_layouts")
    check("lesson explains both stream types", "GAMING" in txt and "SINGLE-SCREEN" in txt and "facecam on top" in txt and "follows the main person" in txt)
    kai = "Make me a funny streamer clip from a Kai Cenat livestream. Pick any of his streams you can find and make the most out of it."
    r = intent.rule_parse(kai)
    check("router (shared code) reads the Kai request: 1 clip, Kai Cenat, no url", r["clip_count"] == 1 and r["streamer_or_channel"] == "Kai Cenat" and not r["source_url"], r)
    check("watermark only from the user's words (no text -> not forced on)", worker._watermark_from_text(kai) in (None, False))
    check("shared layout classifier module is importable by the profile's worker", hasattr(streamlayout, "classify"))
    if "--pipeline" in sys.argv:
        src = HERE / "tests" / "samples" / "kai_single.mp4"
        P.uploads_tmp.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, P.uploads_tmp / "kai_single.mp4")
        jid = appcore.new_job_id()
        spec = {"source": {"type": "file", "value": "kai_single.mp4", "streamer": None}, "count": 1, "ctype": "stream", "style": "funny", "estimate": 0, "trend": False}
        appcore._write(appcore.job_file(u, jid), {"id": jid, "kind": "clip", "state": "queued", "spec": spec, "chat_id": None,
                       "created": datetime.now().isoformat(timespec="seconds"), "steps": [], "log": []})
        env = dict(os.environ); env["PYTHONIOENCODING"] = "utf-8"
        out = open(P.jobs / f"{jid}.out.txt", "w", encoding="utf-8")  # closed in the finally below
        subprocess.run([sys.executable, str(HERE / "worker.py"), "--user", NAME, "--job", jid], cwd=str(HERE), env=env, stdout=out, stderr=subprocess.STDOUT, timeout=1500)
        out.close()
        job = json.loads(Path(appcore.job_file(u, jid)).read_text(encoding="utf-8"))
        check("new profile: clip job finished", job.get("state") == "done", job.get("error"))
        stem = (job.get("result") or {}).get("clips", [None])[0]
        cj = json.loads(appcore.clip_json(u, stem).read_text(encoding="utf-8")) if stem else {}
        check("new profile: single-screen layout, tracked crop, not split", cj.get("stream_layout") == "single" and cj.get("layout") == "track", (cj.get("stream_layout"), cj.get("layout")))
        check("new profile: no watermark in the plan", (cj.get("plan") or {}).get("watermark") in (None, "", False), cj.get("plan"))
        check("new profile: quality gate + caption coverage recorded", bool(cj.get("quality_gate")) and cj.get("caption_coverage") is not None)
        print("   clip:", stem, "| layout:", cj.get("layout"), "| gate ok:", (cj.get("quality_gate") or {}).get("ok"), "| coverage:", cj.get("caption_coverage"))
finally:
    try:
        profiles.delete_user(NAME, PW)
    except Exception as ex:
        print("delete failed:", ex)
    gone = not (profiles.USERS / NAME).exists()
    check("temporary profile deleted", gone)
print(f"\n{ok} passed, {bad} failed")
sys.exit(1 if bad else 0)

