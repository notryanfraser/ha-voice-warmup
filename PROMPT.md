# Prompt for improving a Home Assistant voice setup

Give the prompt below to an AI coding assistant (Claude Code or similar) that has access to your Home Assistant. It is written for a small local instruct model (Qwen3-4B-Instruct-2507 served by Ollama through HA's built-in Ollama integration) and HA's standard Assist tools. It works in stages: audit first, then changes only with your approval.

Step 6 refers to the scripts in this repo (`ollama-preload.sh`, `capture_ha_prompt.py` and the others), so the assistant can use them instead of writing its own.

---

````markdown
You are helping me improve my Home Assistant voice setup. I use the Assist pipeline with a small local instruct model (Qwen3-4B-Instruct-2507, Q4_K_M, served by Ollama through HA's built-in Ollama integration) and HA's standard Assist tools. Work in this order: audit, report, then change things with my approval. Use read-only calls until I say go. Never operate garage doors, locks or alarms to test anything.

## Why this matters

A 4B model is fast and fine at tool calling, but it is weak at three things: choosing between many similar entities, answering from memory (it is often wrong and confident), and following long prompts. So don't try to make the model smarter. Make it do less. Most of the work belongs in HA, in this order:

1. **Built-in intents** (`prefer_local_intents` on) handle plain control with no model involved.
2. **Sentence-trigger automations** handle anything with structure, such as status questions, routines and music. They answer in under a second and never reach the model.
3. **The model** only gets what is left: open questions and fuzzy phrasing. Give it a small, well-named set of entities and a short prompt.

## Step 1: Audit (read-only)

Report back on:

- **The conversation agent.** Model, context size, keep-alive, thinking on or off, history length, and whether `prefer_local_intents` is on. Targets:
  - Context 8192, and the same number in whatever preloads the model, so the first request doesn't reload it.
  - Keep-alive forever.
  - Thinking off.
  - History about 6 messages. At the default 20, a follow-up after a long answer overflowed the context and failed with "Unexpected error during intent recognition".
- **Exposure.** Count the entities exposed to Assist. If it is in the hundreds, that is the biggest problem. I cut mine from about 400 to under 100 and accuracy and speed both improved.
  - Expose one entity per thing a person would name: the wall dimmer or room group, not the bulbs behind it. Expose the one media player people use, not its Cast, Plex and AirPlay duplicates.
  - Turn off "expose new entities automatically" so the list only grows on purpose.
  - Add spoken aliases ("Office Lights", "Kitchen Speaker"), and aliases on areas ("Kids' Room", "Guest Room").
  - Never expose garage doors, locks or alarms to voice.
  - Watch for aliases that are also another device's name, such as a PC and a server that share a name. Those make wrong-device actions.
- **Satellites.** Which areas have one, and whether each satellite's device is assigned to the right area. Everything room-aware depends on this.
- **Existing voice automations.** List all sentence-trigger automations, then check for overlaps (see Step 3).
- **Speech.** Which STT and TTS I use and the time to first audio. Whisper `small.en` is a big accuracy step up from `base.en`. If whisper.cpp is in use, `--suppress-nst` stops the satellite's own chime being transcribed as "*Ding*". Streaming TTS (speaks each sentence as it completes) makes long answers feel much faster.

Use `conversation/agent/homeassistant/debug` (WebSocket) with a satellite's `device_id` to see what a sentence would match without running it.

## Step 2: The best kinds of voice automation

Propose and build these as sentence-trigger automations named `Voice - <Thing> - <Action>`. Rank them by what we'd actually use.

1. **Music, room-aware.** "Play jazz", "play jazz in the kitchen", pause, next, "play it everywhere". Resolve the speaker with one shared script that returns the room's player:
   - First the room named in the sentence.
   - Else the area of the satellite that heard it (`area_id(trigger.device_id)`).
   - Else whichever player is currently playing (this covers Assist on a phone).
   - Reply "There's no speaker in …" if none is found.
   - Every other room-aware command should reuse this.
2. **Status questions in one sentence.** "Is the washer done?", "Where's Sam?", "Is the dishwasher clean?", "How's the server room?", "What needs a look?". Build each from template sensors and reply with a short sentence. These are the most reliable commands, because no model is involved.
3. **Lists and calendar.** A Local To-do list exposed to Assist gives "add milk to the shopping list" for free. Add sentence triggers for "what's on the list" and "what's on today / this weekend / next week" from a calendar.
4. **Announce and tell someone.** "Tell Sam dinner's ready", "announce in the kids' room: lights out".
   - One script takes `message` and either `area` or `person`. Speak on the room's satellite with `assist_satellite.announce`, else through its speaker with `tts.speak`.
   - If the person is away, send a phone push instead.
   - Add a "focus mode" boolean that holds announcements to one room.
5. **Routines.** "Good night" (bedtime scene, then read out anything left open or on), "I'm heading out", "Good morning" (weather, today's calendar, what needs attention).
   - Routines may report open doors but should never close a garage door or lock by voice without a confirmation.
6. **Confirmations for anything risky.**
   - Store the pending action in an `input_text` as JSON (action, value, epoch time) and ask a question.
   - A separate automation takes "yes" or "no" and acts only if the request was less than 60 seconds old.
   - Clear the helper either way.
7. **Timers and alarms.** Built in. Check they work on each satellite.
8. **Web search for open questions** (see Step 4).

Rules for every sentence-trigger automation:

- Find the room from the satellite's area, never from names in the sentence.
- Always return a spoken reply, even on failure. Silence reads as "it's broken".
- Keep replies to one or two short sentences.
- Write sentences with optional and alternative words: `[the] lights`, `(turn on|switch on)`. Cover the three or four ways people actually say it.
- Keep a human-readable list of every command and update it with each change.

## Step 3: Overlapping sentences (this bites)

HA runs every automation whose sentence trigger matches and speaks the first reply that comes back. It does not pick the best match. A catch-all like `Play {requested_music}` will also fire for "play rain sounds in the bedroom", and both automations will act.

After adding or changing any phrasing, test it. Write a small script that, for each sentence you plan to support, counts how many automations match. The fix is a condition on the catch-all that skips sentences another automation owns.

## Step 4: Web search for general questions

A small model will answer current-events questions from memory, wrongly and confidently. What worked for me:

- Add a search tool. I used the "Tools for Assist" custom integration (`llm_intents`, via HACS or the Marketplace) with only its web search turned on, backed by a self-hosted SearXNG. Leave every other tool off. With two LLM APIs enabled, HA prefixes tool names (`assist__…`, `search-services__search_web`).
- Add this to the agent's prompt. A soft hint ("you may search") was ignored: *"If the question is not about this home, your first reply must be a call to the search tool with a short query made from the user's own words. Do this even if you think you know the answer, because your memory is out of date. Then answer from the results in one or two short sentences of plain text. Never tell the user to look it up themselves."*
- Put today's date in the prompt with a template (`Today is {{ now().strftime('%A, %B %-d, %Y') }}`). Without it the model searched with stale years.
- Because the date changes the prompt every night, the cache goes stale at midnight (see Step 6 for the re-warm automation).
- Keep SearXNG simple: JSON output on, limiter off, two or three engines, 2-second timeout per engine. Google and Brave rate-limit bursts, and Yahoo held up best for me. Test the engines before trusting them.
- Don't enable a second search tool such as Wikipedia beside the web one. The model got confused choosing and refused more often.
- Resist adding more wording. Tiny prompt changes ("no more than two sentences") made the model skip the search.

## Step 5: Test before you trust

- Make a list of 20 to 30 real commands: single devices, a brightness, a colour, a whole area, two devices at once, a misheard name, stray speech, thanks, a general question, a state question.
- Replay them straight to Ollama with HA's captured request and score the tool it chooses. Don't execute action calls. Score them and answer with a canned success.
- Judge on wrong actions first, then accuracy, then latency. Warm median should be a few seconds. A wrong device is worse than a slow answer.
- Re-run the list after every change to the prompt, exposure or aliases.
- If the box preloads the model with HA's real system prompt and tools at boot (Step 6), refresh that capture after changing exposed entities, aliases or areas.

## Step 6: Keep the model warm (this is where latency comes from)

On a small box the slow part is reading the system prompt and tool list (about 6,000 tokens with ~100 exposed entities), not writing the answer. A cold first request took me 13 s. A warm one takes about 3 s. Build these three things. Ready-made versions of all of them are in https://github.com/notryanfraser/ha-voice-warmup: read them, adapt them to this setup, and explain what you changed.

**1. Preload at boot.** Create a systemd service on the model host that runs after Ollama and the speech services:
- Wait for Ollama, STT and TTS to be up first. Load the model last so its memory isn't taken by them.
- Load it with `num_ctx` equal to the HA agent's context setting and `keep_alive: -1`. If the numbers differ, HA's first request reloads the model.
- Check `/api/ps` and confirm the model is 100% on the GPU (`size_vram / size`). If it isn't, unload, drop the page cache, wait and retry, up to three times. Ollama silently puts part of the model on the CPU if memory is still being freed, which makes every answer much slower.
- Use the HTTP API, not the `ollama` CLI. The CLI fails under systemd without `$HOME`.
- Then send one request with HA's actual system prompt and tools (`num_predict: 1`) so the prompt cache is already built.

**2. Capture HA's real request for that warm-up.** Make a small script that asks the agent a harmless question while capturing the request body HA sends to Ollama, and saves it to a file the preload reads. Re-run it after any change to exposed entities, aliases, areas, tools or the prompt. A stale capture isn't harmful, but the first request goes back to being slow.

**3. Re-warm when the prompt changes.** If the prompt contains the date or time, it changes every night and the cache goes stale. Add an automation at 00:00:30 that asks the agent a trivial question ("What time is it?") so the first real question of the day isn't the one that pays. Name it `Voice - Midnight - Warm Agent Prompt`.

Also check these, because they decide whether the warm-up helps:
- Ollama listens on all interfaces (`OLLAMA_HOST=0.0.0.0` in a systemd override, not the unit file, which installer upgrades overwrite).
- `OLLAMA_MAX_LOADED_MODELS=1`, so two models never fight for memory.
- The agent's history length is small (6), so long follow-ups don't overflow the context.
- Measure before and after: time to first token for a cold request, a warm request, and a request after midnight.

## Ground rules

- Show me a diff or plan before you change anything. Back up automations before editing.
- One change at a time, then re-test.
- Don't put secrets in automations. Use `!secret`.
- Report what you changed, what you measured, and what you would not touch.
- If something looks like it needs a bigger model or more hardware, say so plainly rather than adding prompt text to compensate.
````
