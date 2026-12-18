"""How different people livestream, as Clip Farmer skills.

This is local code. Looking it up does not call an AI and does not spend credits.
A named profile wins. Otherwise the streamer's categories pick a format.
The picture still wins at edit time: a measured facecam overrides this hint.
"""
import re

FORMATS = {
    "gaming_facecam": {
        "format": "gaming_facecam", "ctype": "gaming", "style": "clutch",
        "label": "Gaming with a facecam",
        "how": "A small face box sits on top of gameplay. The game is the subject and the face reacts to it.",
        "clip": "Cut on the play, not the queue time. Keep the facecam visible. Punch in on the kill or the callout.",
        "avoid": "Don't crop the game UI out, and don't treat a quiet lobby as the moment.",
    },
    "just_chatting": {
        "format": "just_chatting", "ctype": "stream", "style": "storytime",
        "label": "Just Chatting",
        "how": "One camera, a person talking in a room. No game, or a screen they are only glancing at.",
        "clip": "Start on the claim or the punchline. Captions carry the clip. One face, centred, never split.",
        "avoid": "Don't split a talking-head stream into a fake gameplay layout.",
    },
    "irl": {
        "format": "irl", "ctype": "irl", "style": "hype",
        "label": "IRL / outside",
        "how": "A camera follows them through a crowd, a street, or a stunt. The room is not fixed.",
        "clip": "Start on the scream, the crowd, or the stunt payoff. Follow the main person. Blur bystanders' plates and private details.",
        "avoid": "Don't open on the walk to the location. Don't hold a stranger's face as the subject.",
    },
    "marathon": {
        "format": "marathon", "ctype": "stream", "style": "funny",
        "label": "Marathon / subathon",
        "how": "A multi-day stream in a house with friends, guests, and dares. Energy comes in spikes between long quiet stretches.",
        "clip": "Take the spike: the guest reaction, the dare payoff, the group yell. If several people are in frame, keep all of them.",
        "avoid": "Don't clip the hours of waiting. Don't split the group so only one face survives.",
    },
    "reaction": {
        "format": "reaction", "ctype": "stream", "style": "funny",
        "label": "Reacting to a video",
        "how": "They watch something else and talk over it. The joke is their reaction, not the other video.",
        "clip": "Show a beat of what they saw, then their face on the reaction. Captions on their words.",
        "avoid": "Don't build the Short out of the other creator's footage. Don't cover their watermark.",
    },
    "podcast": {
        "format": "podcast", "ctype": "podcast", "style": "storytime",
        "label": "Podcast / interview",
        "how": "Two or more people at a desk, long turns, cameras that can switch.",
        "clip": "Start mid-claim. Switch to whoever is speaking, no faster than every 1.5 seconds. Almost no memes.",
        "avoid": "Don't add shake, glitch, or a gaming split.",
    },
    "booth": {
        "format": "booth", "ctype": "irl", "style": "hype",
        "label": "Studio / booth",
        "how": "A music or creator session: someone in a booth or at a desk making something while people pull up.",
        "clip": "Use the hook of the song or the guest's first reaction. Keep the face and the booth in frame.",
        "avoid": "Don't clip a long instrumental with nobody reacting.",
    },
    "vtuber": {
        "format": "vtuber", "ctype": "stream", "style": "funny",
        "label": "VTuber",
        "how": "An avatar is the face. There is no real person to face-track. Games or karaoke sit beside the model.",
        "clip": "If the model is the whole frame, keep it full frame. If a game is beside the model, split with the model on top.",
        "avoid": "Don't run face-follow on a PNG avatar. Don't crop the model down to a real-face box.",
    },
    "produced": {
        "format": "produced", "ctype": "general", "style": "hype",
        "label": "Produced video, not a livestream",
        "how": "This creator mostly publishes edited videos, not a facecam livestream.",
        "clip": "Cut the challenge or the result. Treat it as a finished video, not a VOD with a cam to split.",
        "avoid": "Don't invent a facecam layout that isn't there.",
    },
}

# key = letters and digits of the display name, same rule as knowledge._key
PROFILES = {
    "ishowspeed": {"format": "irl", "style": "hype",
                   "how": "IShowSpeed livestreams as chaos IRL: football challenges, crowds, and sudden screams, plus the occasional FIFA or wrestling game. The camera follows him. The stream is the reaction, not a calm sit-down.",
                   "clip": "Cut on the scream or the trick landing. One person, full height, unless a game is clearly the picture.",
                   "avoid": "Don't open on him walking. Don't use a quiet gaming-split on an outdoor stream."},
    "kaicenat": {"format": "marathon", "style": "funny",
                 "how": "Kai Cenat livestreams as a house marathon: friends in the room, celebrity guests, dares, and sometimes a game. The show is the group, not a solo facecam.",
                 "clip": "Take the guest reaction or the dare payoff. If more than one person is in frame, keep them all.",
                 "avoid": "Don't clip the dead hours of a subathon. Don't crop the crew down to one face."},
    "xqc": {"format": "reaction", "style": "funny",
            "how": "xQc livestreams very long variety: he talks over other videos, plays a game in bursts, and rants. The clip is his sentence, which is fast and overlaps whatever is on screen.",
            "clip": "Start on the rant's point. Captions are mandatory. Split only when the game is the subject.",
            "avoid": "Don't make a Short that is mostly someone else's video."},
    "nickeh30": {"format": "gaming_facecam", "style": "clutch", "ctype": "gaming",
                 "how": "NickEh30 livestreams Fortnite with a facecam over the game. The tone is clean, high-skill, and not a rage stream.",
                 "clip": "Cut the clutch or the calm funny callout. Facecam on top, gameplay below. Keep swears out of the hook.",
                 "avoid": "Don't grade it like a villain edit or hunt for a meltdown."},
    "caseoh": {"format": "gaming_facecam", "style": "funny", "ctype": "gaming",
               "how": "CaseOh livestreams seated horror and reaction games. The face is large, the reaction is late and loud, and the scare happens before the yell.",
               "clip": "Show the scare, then hold for his reaction. Big facecam, game still visible.",
               "avoid": "Don't cut the second he yells and miss that he hasn't clocked it yet."},
    "jynxzi": {"format": "gaming_facecam", "style": "hype", "ctype": "gaming",
               "how": "Jynxzi livestreams Rainbow Six with a facecam and constant comms. Rounds are short and loud.",
               "clip": "One round-winning fight or one comms blow-up. Censor the hard swears. Facecam over the round.",
               "avoid": "Don't span a whole match. Don't leave the game audio under a meme."},
    "hasanabi": {"format": "just_chatting", "style": "storytime",
                 "how": "HasanAbi livestreams as a long talking stream: news clips, then a monologue. The camera stays on him.",
                 "clip": "One argument, starting on the thesis sentence. Single frame. Captions do the work.",
                 "avoid": "Don't turn a monologue into a gaming split or a meme montage."},
    "asmongold": {"format": "reaction", "style": "funny",
                  "how": "Asmongold livestreams long deadpan rants, WoW, and reactions to other clips. The joke is the one-line judgment after a setup.",
                  "clip": "Keep a little setup, then the judgment. Single camera when he is only talking.",
                  "avoid": "Don't trim the rant so short that the punchline has no cause."},
    "pokimane": {"format": "just_chatting", "style": "funny",
                 "how": "Pokimane livestreams cozy Just Chatting and collabs, with games as a side activity. The room is calm and the joke is social.",
                 "clip": "One relatable line or one collab reaction. Single frame unless a game is the point.",
                 "avoid": "Don't hype-cut a quiet conversation."},
    "ninja": {"format": "gaming_facecam", "style": "hype", "ctype": "gaming",
              "how": "Ninja livestreams structured high-energy games, usually Fortnite, with a corner facecam and clear comms.",
              "clip": "The play, then the call. Facecam over gameplay. Short.",
              "avoid": "Don't pad with lobby chat."},
    "ludwig": {"format": "marathon", "style": "funny",
               "how": "Ludwig livestreams events and bits more than a daily grind: a produced live show, a stunt, or a sit-down that still has a live audience.",
               "clip": "The bit's payoff. IRL events stay one wide frame; a real game can split.",
               "avoid": "Don't clip the preamble of a segment."},
    "adinross": {"format": "marathon", "style": "hype",
                 "how": "Adin Ross livestreams group Just Chatting and drop-in interviews. People enter the room and the energy spikes.",
                 "clip": "The guest's line or the room's reaction. Keep the group in frame.",
                 "avoid": "Don't isolate one face if the joke is the whole room."},
    "plaqueboymax": {"format": "booth", "style": "hype",
                     "how": "PlaqueBoyMax livestreams from a music setup: beats, a booth, and artists who pull up. It is not a gaming facecam stream.",
                     "clip": "The vocal hook or the artist's first reaction. Keep the booth and the face.",
                     "avoid": "Don't export a long beat with no voice as a Short."},
    "extraemily": {"format": "just_chatting", "style": "funny",
                   "how": "ExtraEmily livestreams chaotic Just Chatting, often with the same friend group. The clip is an outburst with a cause.",
                   "clip": "Cause, then the outburst. Single frame or the whole group.",
                   "avoid": "Don't start on the yell with no cause."},
    "agent00": {"format": "marathon", "style": "funny",
                "how": "Agent00 livestreams with the AMP group: games and house bits, usually more than one person in the room.",
                "clip": "The group reaction. Keep everyone who is part of the joke.",
                "avoid": "Don't crop the crew out."},
    "dukedennis": {"format": "marathon", "style": "funny",
                   "how": "Duke Dennis livestreams with the same house group: challenges, games, and dares. The stream is social.",
                   "clip": "The challenge result. Wide enough for the people in it.",
                   "avoid": "Don't treat it like a solo ranked grind."},
    "fanum": {"format": "marathon", "style": "funny",
              "how": "Fanum livestreams as part of the house group. Bits are short and the room talks over them.",
              "clip": "One bit, captions on the line that lands. Keep the room.",
              "avoid": "Don't split a group shot into a solo facecam."},
    "ironmouse": {"format": "vtuber", "style": "funny",
                  "how": "Ironmouse livestreams as an avatar: long chatting, karaoke, and games next to the model. There is no real face to track.",
                  "clip": "The laugh or the song peak. Keep the model intact.",
                  "avoid": "Don't face-crop the avatar."},
    "tyler1": {"format": "gaming_facecam", "style": "rage", "ctype": "gaming",
               "how": "Tyler1 livestreams League with a facecam and intense comms. The arc is the game, then the explosion.",
               "clip": "The fight, then the reaction. Censor hard swears. Facecam over the rift.",
               "avoid": "Don't meme over the actual play."},
    "shroud": {"format": "gaming_facecam", "style": "clutch", "ctype": "gaming",
               "how": "Shroud livestreams aim-focused FPS. The skill is quiet. The facecam is small and the crosshair is the story.",
               "clip": "The shot or the clutch. Light punch-in. Almost no stickers.",
               "avoid": "Don't add airhorns or a rage grade to a calm play."},
    "joerogan": {"format": "podcast", "style": "storytime", "ctype": "podcast",
                 "how": "Joe Rogan records long desk conversations with a guest. It is an interview, not a gaming stream.",
                 "clip": "One claim, speaker switch, clean captions. 30–55 seconds is fine.",
                 "avoid": "Don't meme-edit an interview."},
    "mrbeast": {"format": "produced", "style": "hype",
                "how": "MrBeast publishes produced challenge videos. He is not a daily facecam livestreamer.",
                "clip": "The challenge result. No invented facecam split.",
                "avoid": "Don't look for a Twitch VOD layout."},
    "stableronaldo": {"format": "irl", "style": "hype",
                      "how": "Stable Ronaldo livestreams IRL stunts and football bits, camera following him, crowd close.",
                      "clip": "The stunt payoff. Follow him. Blur bystanders.",
                      "avoid": "Don't open on travel."},
    "emiru": {"format": "just_chatting", "style": "funny",
              "how": "Emiru livestreams Just Chatting and variety with friends. The joke is social and the camera is on the people.",
              "clip": "One exchange. Keep the people who are talking.",
              "avoid": "Don't turn a conversation into a gameplay split."},
    "cinna": {"format": "just_chatting", "style": "funny",
              "how": "Cinna livestreams Just Chatting and collabs. Reactions are the moment, not a ranked game.",
              "clip": "The reaction line. Single frame or the pair.",
              "avoid": "Don't hunt for a clutch that isn't the stream."},
}


def _key(name):
    return re.sub(r"[^a-z0-9]+", "", (name or "").lower())


def _guess(entry):
    text = " ".join(entry.get("categories") or []).lower()
    if any(w in text for w in ("podcast",)):
        return "podcast"
    if any(w in text for w in ("irl", "vlog")):
        return "irl"
    if any(w in text for w in ("reaction", "react")):
        return "reaction"
    if any(w in text for w in ("fortnite", "valorant", "league", "minecraft", "counter-strike", "call of duty",
                               "apex", "gta", "rainbow", "overwatch", "roblox", "warzone")):
        return "gaming_facecam"
    return "just_chatting"


def for_entry(entry):
    """Skill card for a knowledge-base streamer. None if there is no entry."""
    if not entry:
        return None
    spec = PROFILES.get(_key(entry.get("name")))
    if spec is None:
        for alias in entry.get("aliases") or []:
            spec = PROFILES.get(_key(alias))
            if spec:
                break
    base = dict(FORMATS[spec["format"] if spec else _guess(entry)])
    if spec:
        base.update(spec)
        base["named"] = True
    else:
        base["named"] = False
        base["how"] = f"{entry.get('name')} has no personal profile yet, so this uses the {base['label'].lower()} format from their categories."
    base["name"] = entry.get("name")
    return base


def line(card):
    if not card:
        return ""
    return f"{card['name']} livestreams as {card['label']}: {card['how']} Clip it like this: {card['clip']}"


def overview():
    """How livestreams differ, with three concrete people. No network, no credits."""
    bits = ["Livestreams are not one layout. I pick the format, then the picture can override me."]
    for key in ("kaicenat", "ishowspeed", "nickeh30"):
        bits.append(PROFILES[key]["how"])
    bits.append("Just Chatting stays one frame. A real game with a face box splits. IRL follows the person. Podcasts switch speakers. A VTuber is never face-tracked.")
    return " ".join(bits)


def compare(entry_a, entry_b):
    a, b = for_entry(entry_a), for_entry(entry_b)
    if not a or not b:
        return ""
    return (f"**{a['name']}** — {a['label']}. {a['how']} {a['clip']}\n\n"
            f"**{b['name']}** — {b['label']}. {b['how']} {b['clip']}")


def answer(text, entries):
    """Local reply for a how-do-they-stream question. entries are knowledge records."""
    if not entries:
        return overview()
    if len(entries) >= 2:
        return compare(entries[0], entries[1])
    card = for_entry(entries[0])
    return f"**{card['name']}** — {card['label']}.\n\n{card['how']}\n\nWhen I clip this: {card['clip']}\n\nI won't: {card['avoid']}"
