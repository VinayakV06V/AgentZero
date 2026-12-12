# Running AgentZero for free with Ollama

[Ollama](https://ollama.com) runs an open-source AI model on your own computer.
No account, no API key, no cost. AgentZero talks to it at `http://localhost:11434`.

**You need:** about 8 GB of free RAM (16 GB total is comfortable) and about 5 GB of disk.

## 1. Install

Download from <https://ollama.com/download> and open the app once.
On the first screen choose **"No thanks, I'll use Ollama locally"**. An account is not needed.

## 2. Download the model

```bash
ollama pull qwen2.5-coder:7b
```

This is a one-time download of about 4.7 GB. After it finishes, Ollama works offline.

## 3. Point AgentZero at it

In your `.env` file:

```
AGENTZERO_PROVIDER=ollama
AGENTZERO_MODEL=qwen2.5-coder:7b
```

## 4. Check everything

```bash
python -m agentzero doctor
python -m agentzero llm "Write SQL to count the rows in a table called users"
```

`doctor` should show `[OK]` for "Ollama running" and "Model qwen2.5-coder:7b pulled".

## Troubleshooting

**`pull model manifest ... i/o timeout`**
Your network cannot reach Ollama's download server (`registry.ollama.ai`). Try, in order:

1. Retry once. It can be a temporary glitch.
2. Open <https://registry.ollama.ai> in a browser. If it does not load, the network is blocking it.
3. Use a phone hotspot just for the download, then switch back. The model stays on disk.
4. Change DNS to `8.8.8.8` / `1.1.1.1`. On Windows: Settings > Network & Internet > your connection >
   Hardware properties > DNS server assignment > Edit > Manual.
5. Pause any VPN, proxy or antivirus web shield and retry.

**Slow or interrupted download**
Run the same `ollama pull` command again. It resumes where it stopped, so it is safe to leave it running overnight.

**`doctor` says "Ollama running: FAIL"**
Open the Ollama app, or run `ollama serve` in a terminal and leave it open.

**Answers are very slow**
Close heavy programs (browsers with many tabs). A smaller model also works:
`ollama pull qwen2.5-coder:3b` and set `AGENTZERO_MODEL=qwen2.5-coder:3b`.
