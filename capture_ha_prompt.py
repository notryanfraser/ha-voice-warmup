#!/usr/bin/env python3
"""Capture the system prompt and tools HA's voice agent sends to Ollama, and save them
for ollama-preload.sh to warm with.

Run this ON THE OLLAMA HOST, as root (tcpdump needs it), after any change to exposed
entities, aliases, areas, tools or the agent's prompt:

    sudo HA_URL=http://homeassistant.local:8123 HA_TOKEN=<long-lived token> \
         AGENT_ID=conversation.your_agent python3 capture_ha_prompt.py

It asks the agent one harmless question ("What time is it?") through HA while tcpdump
records the HTTP request HA sends to Ollama, then writes the system prompt, tool list and
options to /var/lib/ollama-preload/ha-request.json.

Limits: needs plain HTTP between HA and Ollama (the default), and tcpdump installed.
Create the token in HA: your profile > Security > Long-lived access tokens. Don't paste it
into a shared chat or commit it; pass it on the command line or from a file you protect.
"""
import json, os, re, struct, subprocess, sys, tempfile, time, urllib.parse, urllib.request

HA_URL = os.environ["HA_URL"].rstrip("/")
HA_TOKEN = os.environ["HA_TOKEN"]
AGENT_ID = os.environ["AGENT_ID"]
OLLAMA_PORT = int(os.environ.get("OLLAMA_PORT", "11434"))
OUT = os.environ.get("WARM_FILE", "/var/lib/ollama-preload/ha-request.json")
HA_HOST = urllib.parse.urlparse(HA_URL).hostname

# pcap link types -> length of the link-layer header in front of the IP packet
LINK = {1: 14, 113: 16, 276: 20}   # Ethernet, Linux cooked v1, Linux cooked v2 (tcpdump -i any)


def requests_in(pcap):
    d = open(pcap, "rb").read()
    linktype = struct.unpack("<I", d[20:24])[0]
    hdr = LINK[linktype]
    off, streams = 24, {}
    while off < len(d):
        _, _, cl, _ = struct.unpack("<IIII", d[off:off + 16])
        pkt = d[off + 16:off + 16 + cl]; off += 16 + cl
        ip = pkt[hdr:]
        if not ip or ip[0] >> 4 != 4:      # IPv4 only
            continue
        tcp = ip[(ip[0] & 15) * 4:]
        sport, dport, seq = struct.unpack(">HHI", tcp[:8])
        pl = tcp[(tcp[12] >> 4) * 4:]
        if dport == OLLAMA_PORT and pl:
            streams.setdefault(sport, {})[seq] = pl
    for s in streams.values():             # reassemble each connection in sequence order
        data = b"".join(s[k] for k in sorted(s))
        for m in re.finditer(rb"POST /api/chat HTTP/1.1\r\n(.*?)\r\n\r\n", data, re.S):
            n = int(re.search(rb"(?i)content-length: (\d+)", m.group(1)).group(1))
            yield json.loads(data[m.end():m.end() + n])


def main():
    if os.geteuid() != 0:
        sys.exit("run as root (tcpdump needs it)")
    with tempfile.TemporaryDirectory() as t:
        pcap = os.path.join(t, "c.pcap")
        dump = subprocess.Popen(
            ["tcpdump", "-i", "any", "-s", "0", "-U", "-w", pcap,
             f"tcp dst port {OLLAMA_PORT} and src host {HA_HOST}"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(2)
        try:
            req = urllib.request.Request(
                f"{HA_URL}/api/conversation/process",
                data=json.dumps({"text": "What time is it?", "language": "en", "agent_id": AGENT_ID}).encode(),
                headers={"Authorization": f"Bearer {HA_TOKEN}", "Content-Type": "application/json"})
            r = json.load(urllib.request.urlopen(req, timeout=120))
            print("HA answered:", r["response"]["speech"]["plain"]["speech"])
        finally:
            time.sleep(1); dump.terminate(); dump.wait()
        # first request that carries tools = the real agent request
        first = next((x for x in requests_in(pcap) if x.get("tools")), None)
        if first is None:
            sys.exit("no Ollama request with tools captured: is HA reaching Ollama over plain HTTP on "
                     f"port {OLLAMA_PORT}, and is AGENT_ID right?")
    out = {"model": first["model"], "messages": [first["messages"][0]],   # system prompt only
           "tools": first["tools"], "options": first.get("options", {})}
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w") as f:
        json.dump(out, f)
    os.chmod(OUT, 0o644)
    print(f"Saved {OUT}: model {out['model']}, system prompt {len(out['messages'][0]['content'])} chars, "
          f"{len(out['tools'])} tools, options {out['options']}")


if __name__ == "__main__":
    main()
