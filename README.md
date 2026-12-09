# Keep the HA voice model warm

Also in this repo: [PROMPT.md](PROMPT.md), a prompt you can give an AI coding assistant to audit and improve a Home Assistant voice setup (exposure, voice automations, web search, testing). Its Step 6 uses the files below.

Four small pieces that cut the first-request time of a local Ollama voice agent from about
13 s to about 3 s (measured on a Jetson Orin Nano with Qwen3-4B-Instruct and ~100 exposed
entities). The slow part is reading HA's 6,000-token system prompt and tool list, not
writing the answer, so the goal is to have that prompt already in the model's cache.

| File | Where it runs | What it does |
|---|---|---|
| `ollama-override.conf` | model host | Ollama settings: listen on the network, never unload, one model at a time |
| `ollama-preload.sh` + `ollama-preload.service` | model host, at boot | Loads the model at the right context, checks it is 100% on the GPU (retries if not), then warms the cache with HA's real prompt |
| `capture_ha_prompt.py` | model host, by hand | Records the exact system prompt and tools HA sends and saves them for the preload |
| `midnight-warm-automation.yaml` | Home Assistant | Re-warms the cache after midnight if your prompt contains the date |

## Install (model host, Linux with systemd)

1. Set Ollama's environment: `sudo systemctl edit ollama`, paste in `ollama-override.conf`,
   then `sudo systemctl restart ollama`.
2. Look at HA's agent options (Settings > Devices & services > Ollama > your agent) and note
   the **model tag** and **context window size**. The preload's `CTX` must equal that number.
3. `sudo cp ollama-preload.sh /usr/local/bin/ && sudo chmod +x /usr/local/bin/ollama-preload.sh`
4. Edit `ollama-preload.service`: set `MODEL`, `CTX`, and `WAIT_PORTS` (your STT/TTS ports on
   this host; empty if they run elsewhere), and add those services to `After=` / `Wants=`.
   Then `sudo cp ollama-preload.service /etc/systemd/system/ && sudo systemctl daemon-reload &&
   sudo systemctl enable ollama-preload`.
5. Capture HA's prompt (needs `tcpdump`; see the header of `capture_ha_prompt.py`):
   `sudo HA_URL=... HA_TOKEN=... AGENT_ID=conversation.your_agent python3 capture_ha_prompt.py`
6. Test: `sudo systemctl start ollama-preload && journalctl -u ollama-preload -n 20`.
   You want `loaded, 100% GPU` and `warmed HA prompt: ... tokens in ... s`.
7. Add `midnight-warm-automation.yaml` in HA, with your agent's id.

## Rules that keep it working

- **CTX must equal the HA agent's context size.** If they differ, HA's first request reloads
  the model and everything above is wasted.
- Re-run `capture_ha_prompt.py` after changing exposed entities, aliases, areas, tools or the
  prompt. A stale capture is harmless but the first request is slow again.
- The model must be 100% on the GPU. Anything less means every answer is much slower; check
  with `curl -s localhost:11434/api/ps` (compare `size_vram` to `size`).
- The capture needs plain HTTP between HA and Ollama. If HA reaches Ollama over HTTPS or a
  proxy, capture by another route (e.g. Ollama's debug logging) or skip the capture and the
  preload will just load the model without warming it.
- The preload uses the HTTP API on purpose: the `ollama` CLI fails under systemd without `$HOME`.

## Check it worked

Restart the model host, wait for boot to finish, and time the first voice question. Then ask a
second one. With the warm-up the two should be within a second or so of each other.

## License

MIT, see [LICENSE](LICENSE).
