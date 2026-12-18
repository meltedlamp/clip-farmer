"""Clip Farmer - Aman's own prompt-driven clip agent.

  clipfarmer.bat                         chat mode (type prompts, 'exit' to quit)
  clipfarmer.bat "make 3 NickEh30 GTA 6 villain-arc Shorts and post them on Melted"
options:
  --provider NAME   force one AI (ollama, gemini, groq, openrouter, sambanova, cloudflare, cerebras, mistral)
  --channel NAME    YouTube channel from channels.json (default melted)
  --yes             post without the 'Post? y/n' question (careful!)
  --no-post         block every upload/post for this run (safe testing)
  --providers       show which AIs are ready and exit
  --max-steps N     stop after N tool steps per prompt (default 30)
  --auth            sign in the --channel YouTube channel (browser opens; you approve it yourself)
profiles (everybody gets their own private folder, channels, keys, clips and history):
  --signup          create a new profile (asks for a username + password, then logs you in)
  --login           log in (the owner profile 'melted' sets its password the first time)
  --logout          log out (a login lasts 7 days)
  --whoami          show who is logged in
  --user NAME       use / switch to this profile (asks for the password if it is not the logged-in one)
v2 (dashboard + review queue):
  --app             open the Clip Farmer dashboard (same as the desktop shortcut)
  --queue           list the review queue          --approve STEM   approve one clip (asks y/n)
  --reject STEM --reason R                           --upload-approved  upload approved clips (asks y/n each)
  --run-scheduled   upload scheduled clips that are due (for Windows Task Scheduler)
  --study N         study N popular public Shorts   --style-study URL...  study given channels/Shorts
  --refresh-knowledge [N]  refresh the streamer knowledge base    --stats  refresh channel stats
"""
import argparse
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
for s in (sys.stdout, sys.stderr):
    try:
        s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

import providers  # noqa: E402
import profiles as users  # noqa: E402


def load_user_env(user):
    """Load ONLY this user's keys. The owner 'melted' keeps using the original .env; other profiles use
    their own users\\NAME\\.env and never inherit the owner's keys."""
    if user.legacy:
        try:
            from dotenv import load_dotenv
            load_dotenv(user.env_file, override=False)
        except Exception:
            pass
        return
    for k in providers.KEY_ENVS:
        os.environ.pop(k, None)
    for k, v in user.read_env().items():
        os.environ[k] = v

BANNER = r"""
   _____ _ _         ______
  / ____| (_)       |  ____|
 | |    | |_ _ __   | |__ __ _ _ __ _ __ ___   ___ _ __
 | |    | | | '_ \  |  __/ _` | '__| '_ ` _ \ / _ \ '__|
 | |____| | | |_) | | | | (_| | |  | | | | | |  __/ |
  \_____|_|_| .__/  |_|  \__,_|_|  |_| |_| |_|\___|_|
            | |
            |_|     CLIP FARMER - your own clip agent (free AI)
"""

SYSTEM = """You are Clip Farmer, Aman's clip agent. You turn livestream moments into YouTube Shorts using ONLY the tools.
Workflow for "make N Shorts of STREAMER":
1. youtube_status (check login and uploads left).
2. find_clips(streamer, game, count) - most-viewed recent clips.
3. For each chosen clip_id: render_short(clip_id, effect). Use effect "villain" for evil/villain/chaos moments, "horror" for scary/horror-meme moments, else "none".
4. Optional transcribe(stem) to hear what was said.
5. write_metadata(stem, title, hashtags): catchy title 40-70 characters, hook first, about THIS moment, one emoji ok. 5-12 hashtags about streamer, game and moment. Credit and #shorts are added for you.
6. Only if Aman asked to post: upload_youtube(stem, privacy). The terminal asks Aman to confirm. Never invent links.
7. After a successful upload, leave the file on disk. The user is asked later whether to delete it, and only they decide.
Do ONLY what Aman asks. "list/find/show clips" = call find_clips, reply with the list, then STOP (no rendering). Make Shorts only when he says make/create/clip/edit. Upload only when he says post/upload.
Rules: one step at a time, use the exact clip_id and stem values from tool results. Respect "do not post". Never use Instagram. No music is added. If a tool returns an error, fix the arguments or explain the problem. When done, give a short summary with titles and links."""


class Log:
    def __init__(self, data_dir=None):
        d = Path(data_dir) if data_dir else HERE / "data"
        d.mkdir(parents=True, exist_ok=True)
        self.f = open(d / "clipfarmer.log", "a", encoding="utf-8")

    def w(self, *parts):
        self.f.write(datetime.now().isoformat(timespec="seconds") + " " + providers.redact(" ".join(str(p) for p in parts)) + "\n")
        self.f.flush()


def short_args(a):
    s = ", ".join(f"{k}={v!r}" for k, v in (a or {}).items())
    return s if len(s) < 140 else s[:137] + "..."


def short_result(r):
    if isinstance(r, dict) and "error" in r:
        return "ERROR: " + str(r["error"])[:200]
    s = json.dumps(r, ensure_ascii=False)
    return s if len(s) < 220 else s[:217] + "..."


def run_prompt(chain, ctx, messages, prompt, max_steps, log, stats):
    import tools
    try:
        import knowledge
        hits = knowledge.find_mentions(prompt)
        if hits:
            messages.append({"role": "system", "content": "Streamer facts (knowledge base): " + " || ".join(knowledge.brief(e) for e in hits)})
    except Exception:
        pass
    messages.append({"role": "user", "content": prompt})
    log.w("USER", prompt)
    w = tools.wants_post(prompt)
    if w is None:
        # a bare "yes" counts as asking to post only if Clip Farmer's last reply offered to post
        last = next((m.get("content") or "" for m in reversed(messages[:-1]) if m["role"] == "assistant"), "")
        w = bool(tools.POS_POST.search(last)) or ctx.post_asked
    ctx.post_asked = w
    if not ctx.post_asked:
        print("   (no posting in this request - Clip Farmer will only prepare things)")
    step = 0
    while True:
        t0 = time.time()
        print("   ... thinking", flush=True)
        try:
            msg, pname, model = chain.chat(messages, tools.tools_for_user(), tools.TOOL_NAMES)
        except providers.AllProvidersFailed as ex:
            print("\n[!] " + str(ex))
            log.w("AI-FAIL", ex)
            messages.pop()
            return
        took = time.time() - t0
        stats.append(("think", pname, round(took, 1)))
        log.w("AI", pname, model, f"{took:.1f}s", msg.get("content", "")[:500], json.dumps([tc["function"] for tc in msg.get("tool_calls", [])]))
        msg.pop("_took", None)
        messages.append(msg)
        calls = msg.get("tool_calls") or []
        if not calls:
            text = (msg.get("content") or "").strip() or "(done)"
            print(f"\nClip Farmer ({pname}, {took:.0f}s): {text}\n")
            return
        for tc in calls:
            step += 1
            name = tc["function"]["name"]
            try:
                args = json.loads(tc["function"].get("arguments") or "{}")
                if not isinstance(args, dict):
                    args = {}
            except Exception:
                args = {}
            print(f"\n>> Step {step}: {name}({short_args(args)})   [AI {took:.0f}s]", flush=True)
            t1 = time.time()
            if step > max_steps:
                res = {"error": f"step limit {max_steps} reached; stop and summarise"}
            else:
                res = tools.run_tool(ctx, name, args)
            dt = time.time() - t1
            stats.append(("tool:" + name, "", round(dt, 1)))
            print(f"   <- {short_result(res)}   ({dt:.0f}s)", flush=True)
            log.w("TOOL", name, json.dumps(args, ensure_ascii=False), "->", json.dumps(res, ensure_ascii=False)[:1500])
            content = json.dumps(res, ensure_ascii=False)
            if len(content) > 3000:
                content = content[:3000] + "...(cut)"
            messages.append({"role": "tool", "tool_call_id": tc["id"], "name": name, "content": content})
        if step > max_steps + 2:
            print("\n[!] Too many steps; stopping this prompt.")
            return


def show_providers(chain):
    print("AI providers (top = first choice):")
    for name, label, ok, why in chain.status():
        print(f"  [{'READY' if ok else ' -- '}] {name:<10} {label}: {why}")


def whoami(user):
    exp = users.session_expiry()
    print(f"  Logged in as: {user.name}" + ("  (owner)" if user.owner else ""))
    if exp:
        print(f"  Login valid until: {exp:%Y-%m-%d %H:%M} (this PC's time)")
    try:
        chs = json.loads(user.channels_file.read_text(encoding="utf-8-sig")).get("channels", {})
    except Exception:
        chs = {}
    print("  YouTube channels: " + (", ".join(chs) if chs else "none yet (add one with  --channel NAME --auth )"))
    try:
        n = sum(1 for _ in open(user.history_file, encoding="utf-8"))
    except OSError:
        n = 0
    print(f"  Prompts run so far: {n}")
    print(f"  Your folder: {user.dir}")


def resolve_user(a, stdin_mode):
    """Who is using Clip Farmer this run? Returns a users.User, or None to stop (a message was printed)."""
    users.ensure_owner()
    cur = users.current_user()
    if a.signup:
        return users.interactive_signup(a.user, stdin_mode)
    if a.login:
        return users.interactive_login(a.user, stdin_mode)
    if a.user:
        want = users.valid_name(a.user)
        if cur and cur.name == want:
            return cur
        return users.interactive_login(want, stdin_mode)
    if cur:
        return cur
    if a.providers:
        return None
    if sys.stdin.isatty():
        return users.prompt_login_or_signup()
    raise users.UserError("Nobody is logged in. Run  clipfarmer.bat --login  (or  --signup  for a new profile) in a normal window first.")


def v2_commands(a, user, tools):
    """v2 review-queue / study / knowledge commands. Returns an exit code, or None for the normal agent."""
    if not (a.queue or a.approve or a.reject or a.upload_approved or a.run_scheduled or a.study is not None
            or a.style_study or a.refresh_knowledge is not None or a.stats):
        return None
    import appcore
    import learn
    from datetime import datetime as _dt
    if a.queue:
        rows = appcore.list_clips(user)
        if not rows:
            print("  The review queue is empty.")
        for c in rows:
            when = f"  at {c['scheduled_at']}" if c.get("scheduled_at") else ""
            print(f"  [{c['status']:<9}] {c['stem']}\n              {c['title']}  ({c['duration']} s){when}")
        return 0
    if a.reject:
        if a.reason not in learn.REJECT_REASONS:
            print("  [!] --reason must be one of: " + ", ".join(learn.REJECT_REASONS))
            return 1
        d = appcore.set_review(user, a.reject, "rejected", reasons=[a.reason], via="cli")
        learn.signal(appcore.paths(user), "reject", reasons=[a.reason], **learn.clip_features(d))
        print(f"  Rejected {a.reject} ({a.reason}). Noted for next time.")
        return 0
    if a.approve:
        try:
            d = appcore.load_clip(user, a.approve)
        except ValueError as ex:
            print("  [!] " + str(ex))
            return 1
        y = d["captions"]["youtube"]
        print(f"  {y['title']}\n  {d.get('duration')} s, {d.get('size_mb')} MB\n  {d['file']}")
        if not sys.stdin.isatty() or input("  Approve this clip for upload? (y/n) ").strip().lower() not in ("y", "yes"):
            print("  Not approved.")
            return 1
        appcore.set_review(user, a.approve, "approved", approved_by_button=True, approved_by_cli=True,
                           approved_at=_dt.now().isoformat(timespec="seconds"), privacy=a.privacy or appcore.get_settings(user)["privacy"])
        learn.signal(appcore.paths(user), "approve", **learn.clip_features(d))
        print("  Approved. Upload it with  clipfarmer.bat --upload-approved  (or the Upload button in the app).")
        return 0
    if a.upload_approved or a.run_scheduled:
        now = _dt.now()
        todo = []
        for c in appcore.list_clips(user, status=["approved", "scheduled"]):
            d = appcore.load_clip(user, c["stem"])
            rv = d.get("review") or {}
            if not rv.get("approved_by_button"):
                continue
            if a.run_scheduled:
                if rv.get("status") != "scheduled" or not rv.get("scheduled_at") or _dt.fromisoformat(rv["scheduled_at"]) > now:
                    continue
            elif rv.get("status") != "approved":
                continue
            todo.append((c["stem"], rv))
        if not todo:
            print("  Nothing to upload.")
            return 0
        ctx = tools.Ctx(channel=a.channel, yes=a.yes or a.run_scheduled, no_post=a.no_post)
        ctx.post_asked = True       # these clips were approved explicitly (button or --approve)
        bad = 0
        for stem, rv in todo:
            appcore.set_review(user, stem, "uploading")
            try:
                r = tools.t_upload_youtube(ctx, stem, privacy=a.privacy or rv.get("privacy") or "private", channel=a.channel)
                if r.get("uploaded"):
                    appcore.set_review(user, stem, "uploaded", link=r.get("link"), video_id=r.get("video_id"))
                    print(f"  Uploaded: {r.get('link')}")
                else:
                    appcore.set_review(user, stem, rv.get("status"), error=r.get("note"))
                    print("  " + str(r.get("note")))
            except tools.ToolError as ex:
                bad += 1
                appcore.set_review(user, stem, "failed", error=str(ex)[:300])
                print("  [!] " + str(ex))
        return 1 if bad else 0
    if a.study is not None:
        import study
        rows = study.study_session(max_videos=max(1, min(a.study, 50)), daily_cap=int(appcore.get_settings(user).get("study_daily_cap", 50)),
                                   idle_only=False, say=lambda t: print("  " + str(t)))
        print(f"  Studied {len(rows)} video(s). Journal:")
        for j in study.read_journal(min(8, len(rows) + 2)):
            print("   - " + j["text"])
        return 0
    if a.style_study:
        import study
        rows = study.study_urls(a.style_study, category="style", say=lambda t: print("  " + str(t)))
        print(f"  Studied {len(rows)} Short(s). Wrote skills\\STYLE_GUIDE.md")
        return 0
    if a.refresh_knowledge is not None:
        import knowledge
        knowledge.build(limit=a.refresh_knowledge, say=lambda t: print("  " + str(t)))
        return 0
    if a.stats:
        import stats
        r = stats.refresh(user, channel=a.channel, say=lambda t: print("  " + str(t)))
        if r.get("ok"):
            ch = r["channel"]
            print(f"  {ch.get('title')}: {ch.get('subscribers')} subscribers, {ch.get('views')} views ({ch.get('source')})")
        else:
            print("  [!] " + "; ".join(r.get("errors", [])))
        return 0 if r.get("ok") else 1
    return None


def main():
    ap = argparse.ArgumentParser(
        description="Clip Farmer - your own prompt-driven clip agent. Every person has their own profile "
                    "(own YouTube channels, AI keys, clips, history).",
        epilog="profile commands:  --signup   --login   --logout   --whoami   --user NAME\n"
               "first time as the owner:  clipfarmer.bat --login --user melted   (you choose the password then)",
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("prompt", nargs="*", help="what to do, e.g. make 3 NickEh30 GTA 6 villain-arc Shorts (empty = chat mode)")
    ap.add_argument("--provider", help="force one AI (ollama, gemini, groq, openrouter, sambanova, cloudflare, cerebras, mistral)")
    ap.add_argument("--channel", help="YouTube channel to use (a new profile adds it with --auth)")
    ap.add_argument("--yes", action="store_true", help="post without the 'Post? y/n' question (careful!)")
    ap.add_argument("--no-post", action="store_true", help="block every upload/post for this run (safe testing)")
    ap.add_argument("--providers", action="store_true", help="show which AIs are ready and exit")
    ap.add_argument("--max-steps", type=int, default=30, help="stop after N tool steps per prompt (default 30)")
    ap.add_argument("--auth", action="store_true", help="sign a YouTube channel in (opens the browser; you approve it yourself)")
    ap.add_argument("--signup", action="store_true", help="create a new profile (asks username + password)")
    ap.add_argument("--login", action="store_true", help="log in (a login lasts 7 days)")
    ap.add_argument("--logout", action="store_true", help="log out")
    ap.add_argument("--whoami", action="store_true", help="show who is logged in")
    ap.add_argument("--user", metavar="NAME", help="profile to use / log in to")
    ap.add_argument("--password-stdin", action="store_true", help=argparse.SUPPRESS)       # scripts and tests only
    ap.add_argument("--delete-account", action="store_true", help=argparse.SUPPRESS)       # needs --user NAME + password
    ap.add_argument("--app", action="store_true", help="open the Clip Farmer dashboard in your browser")
    ap.add_argument("--queue", action="store_true", help="list the review queue")
    ap.add_argument("--approve", metavar="STEM", help="approve one clip in the review queue (asks y/n)")
    ap.add_argument("--reject", metavar="STEM", help="reject one clip (use --reason)")
    ap.add_argument("--reason", default="other", help="reject reason: bad_cut, boring, wrong_moment, caption_error, meme_misfit, audio_issue, too_long, too_short, other")
    ap.add_argument("--privacy", choices=["private", "unlisted", "public"], help="privacy for --approve / --upload-approved")
    ap.add_argument("--upload-approved", action="store_true", help="upload clips you approved (asks y/n for each unless --yes)")
    ap.add_argument("--run-scheduled", action="store_true", help="upload approved clips whose scheduled time has come")
    ap.add_argument("--study", type=int, metavar="N", help="study N popular public Shorts (analysis only)")
    ap.add_argument("--style-study", nargs="+", metavar="URL", help="style study of these channels / Shorts / #hashtags")
    ap.add_argument("--refresh-knowledge", nargs="?", const=40, type=int, metavar="N", help="refresh the streamer knowledge base")
    ap.add_argument("--stats", action="store_true", help="refresh channel stats (read-only)")
    a = ap.parse_args()
    if a.app:
        import webapp
        webapp.main(open_browser=True)
        return 0
    print(BANNER)
    stdin_mode = a.password_stdin
    users.ensure_owner()

    # ---- profile-only commands
    try:
        if a.logout:
            who = users.logout()
            print(f"  Logged out{' ' + who if who else ''}." if who else "  Nobody was logged in.")
            return 0
        if a.whoami:
            cur = users.current_user()
            if cur:
                whoami(cur)
            else:
                print("  Nobody is logged in.  Use  clipfarmer.bat --login  or  --signup")
            return 0
        if a.delete_account:
            if not a.user:
                print("  [!] Use  --delete-account --user NAME  (you must type that profile's password).")
                return 1
            n = users.valid_name(a.user)
            pw = users.read_password(f"  Password for {n} (hidden): ", stdin_mode)
            if not (a.yes or stdin_mode):
                if input(f"  This deletes profile '{n}' and ALL its clips, keys and sign-ins. Type the username to confirm: ").strip().lower() != n:
                    print("  Cancelled.")
                    return 1
            users.delete_user(n, pw)
            print(f"  Profile '{n}' deleted.")
            return 0
        user = resolve_user(a, stdin_mode)
    except users.UserError as ex:
        print("  [!] " + str(ex))
        return 1
    except (EOFError, KeyboardInterrupt):
        print("\n  Cancelled.")
        return 1
    if user is None:
        if a.providers:
            print("  Not logged in. Log in (clipfarmer.bat --login) to see which AIs are ready for your profile.")
            return 0
        return 0
    print(f"  User: {user.name}" + ("  (owner)" if user.owner else ""))
    load_user_env(user)
    import tools
    tools.configure_user(user)
    v2 = v2_commands(a, user, tools)
    if v2 is not None:
        return v2
    if (a.signup or a.login) and not a.prompt and not (sys.stdin.isatty() and not stdin_mode):
        print("  Done. Run  clipfarmer.bat  to start.")
        return 0

    if a.auth:
        if user.legacy:
            ctx = tools.Ctx(channel=a.channel)
        else:
            if not a.channel:
                print("  [!] Say which channel to sign in:  clipfarmer.bat --channel NAME --auth")
                return 1
            try:
                ch = user.add_channel(a.channel)
            except users.UserError as ex:
                print("  [!] " + str(ex))
                return 1
            ctx = tools.Ctx(channel=ch)
            cf = Path(os.environ["YT_CLIENT_FILE"])
            if not cf.exists():
                print(f"  [!] Missing {cf.name}. Make your OWN Google Cloud 'Desktop app' OAuth client for this channel")
                print(f"      (a parent does this), save the downloaded file as:\n      {cf}\n      then run this command again.")
                return 1
        print(f"  Signing in YouTube channel '{ctx.channel}'. Choose the right channel in the browser.")
        try:
            tools.auth.yt_credentials(ctx.c, interactive=True)
            print("  " + tools.auth.yt_check(ctx.c)[1])
        except tools.auth.AuthError as ex:
            print("  [!] " + str(ex))
            return 1
        return 0
    chain = providers.ProviderChain(force=a.provider)
    if a.providers:
        show_providers(chain)
        return 0
    try:
        ctx = tools.Ctx(channel=a.channel, yes=a.yes, no_post=a.no_post)
    except tools.ToolError as ex:
        print("  [!] " + str(ex))
        return 1
    ready = [r for r in chain.status() if r[2]]
    chan = ctx.channel or "none yet (add one with --channel NAME --auth)"
    print(f"  Channel: {chan}   Posting: {'OFF (--no-post)' if a.no_post else ('auto (--yes)' if a.yes else 'asks Post? y/n')}")
    print("  AI: " + (", ".join(r[0] for r in ready) if ready else "none ready - run setup_clipfarmer.bat or add a key to " + (".env" if user.legacy else f"users\\{user.name}\\.env")))
    log = Log(user.data_dir)
    sysmsg = SYSTEM if user.owner else SYSTEM.replace("Aman's", "the user's").replace("Aman", "the user")
    try:
        import tools_v2
        sysmsg += "\n" + tools_v2.system_extra(user)
    except Exception:
        pass
    messages = [{"role": "system", "content": sysmsg}]
    stats = []

    def run_logged(p):
        ctx.trace = []
        t0 = time.time()
        try:
            run_prompt(chain, ctx, messages, p, a.max_steps, log, stats)
        finally:
            tr = ctx.trace
            user.log_history({"prompt": providers.redact(p)[:500], "channel": ctx.channel, "no_post": bool(a.no_post),
                              "seconds": round(time.time() - t0), "tools": [t["tool"] for t in tr],
                              "errors": sum(1 for t in tr if not t["ok"]),
                              "uploaded": [t["link"] for t in tr if t["tool"] == "upload_youtube" and t.get("link")]})

    if a.prompt:
        run_logged(" ".join(a.prompt))
    else:
        print("\n  Type what you want (e.g. make 3 NickEh30 GTA 6 villain-arc Shorts and post them on Melted).")
        print("  Commands: /providers  /status  /new (fresh chat)  /whoami  /logout  exit\n")
        while True:
            try:
                p = input(f"Clip Farmer ({user.name}) > ").strip()
            except (EOFError, KeyboardInterrupt):
                print()
                break
            if not p:
                continue
            if p.lower() in ("exit", "quit", "/exit", "bye"):
                break
            if p == "/providers":
                show_providers(chain)
                continue
            if p == "/whoami":
                whoami(user)
                continue
            if p == "/logout":
                users.logout()
                print("  Logged out.")
                break
            if p == "/status":
                print(json.dumps(tools.t_youtube_status(ctx), indent=1, ensure_ascii=False))
                continue
            if p == "/new":
                messages = [{"role": "system", "content": sysmsg}]
                print("  fresh chat started")
                continue
            try:
                run_logged(p)
            except KeyboardInterrupt:
                print("\n  stopped. (type exit to quit)")
                while messages and messages[-1]["role"] != "user" and messages[-1].get("tool_calls"):
                    messages.pop()
    th = [s[2] for s in stats if s[0] == "think"]
    if th:
        print(f"  (AI thinking: {len(th)} turns, avg {sum(th) / len(th):.0f}s, max {max(th):.0f}s)")
    print("Bye from Clip Farmer.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
