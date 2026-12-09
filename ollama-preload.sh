#!/bin/sh
# Load the Home Assistant voice model into Ollama at boot, fully on the GPU, then warm its
# prompt cache with HA's real system prompt and tools.
#
# Install: /usr/local/bin/ollama-preload.sh (chmod +x), with ollama-preload.service.
# Settings come from the environment (set them in the unit with Environment= lines):
#   MODEL       the exact model tag HA's agent uses          (default below)
#   CTX         MUST equal the context size in HA's Ollama agent options, or HA's first
#               request reloads the model and the preload is wasted
#   WAIT_PORTS  space-separated local TCP ports to wait for before loading, normally your
#               speech services (STT/TTS), so the model is placed after their memory is taken
#   WARM_FILE   request captured by capture_ha_prompt.py
MODEL="${MODEL:-qwen3:4b-instruct-2507-q4_K_M}"
CTX="${CTX:-8192}"
WAIT_PORTS="${WAIT_PORTS:-}"
WARM_FILE="${WARM_FILE:-/var/lib/ollama-preload/ha-request.json}"
API=http://127.0.0.1:11434

# Wait for Ollama itself.
for i in $(seq 60); do curl -sf $API/api/version >/dev/null && break; sleep 1; done

# Wait for each speech service (open port = up).
for p in $WAIT_PORTS; do
  for i in $(seq 90); do
    python3 -c "import socket; socket.create_connection(('127.0.0.1', $p), 1)" 2>/dev/null && break
    sleep 2
  done
done

# Percent of the model in GPU memory. Uses the API: the `ollama` CLI fails under systemd without $HOME.
on_gpu() {
  curl -sf $API/api/ps | python3 -c "import json,sys
m=[x for x in json.load(sys.stdin)['models'] if x['name']=='$MODEL']
print(round(100*m[0]['size_vram']/m[0]['size']) if m else 0)"
}

# Send HA's system prompt and tools once so HA's first real request reuses the cache.
warm() {
  [ -f "$WARM_FILE" ] || { echo "no $WARM_FILE, skipping warm-up (run capture_ha_prompt.py)"; return; }
  python3 -c "import json
r=json.load(open('$WARM_FILE'))
r.update(messages=r['messages']+[{'role':'user','content':'Hello'}], stream=False, keep_alive=-1, think=False)
r['options']=dict(r.get('options',{}), num_predict=1)
print(json.dumps(r))" | curl -sf $API/api/chat -d @- | python3 -c "import json,sys
r=json.load(sys.stdin); print('warmed HA prompt:', r.get('prompt_eval_count'), 'tokens in', round(r.get('prompt_eval_duration',0)/1e9,1), 's')"
}

for try in 1 2 3; do
  curl -sf $API/api/generate -d "{\"model\":\"$MODEL\",\"keep_alive\":-1,\"options\":{\"num_ctx\":$CTX}}" >/dev/null
  g=$(on_gpu)
  if [ "$g" = 100 ]; then echo "$MODEL loaded, 100% GPU"; warm; exit 0; fi
  echo "try $try: only $g% on the GPU, reloading"
  # Ollama splits the model onto the CPU if memory is still being freed: unload, drop caches, retry.
  curl -sf $API/api/generate -d "{\"model\":\"$MODEL\",\"keep_alive\":0}" >/dev/null
  sync; echo 1 > /proc/sys/vm/drop_caches; sleep 5
done
echo "$MODEL could not be loaded fully on the GPU"; exit 1
