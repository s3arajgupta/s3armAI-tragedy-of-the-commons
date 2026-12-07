# Local 14B Inference Setup (Windows + Intel Arc 140V -> WSL)

This workspace is pre-configured for **`DeepSeek-R1-Distill-Qwen-14B`** (`deepseek-r1:14b`, ~9 GB `Q4_K_M`) via `provider: openai_compatible` in `configs/agents_local_14b/`.

## 1. Install & Start Ollama on Windows (Uses Intel Arc 140V via Vulkan)

Run in **Windows PowerShell** (not WSL):

```powershell
# Install Ollama if not installed
winget install Ollama.Ollama

# Quit any background Ollama tray process first, then configure Vulkan iGPU + 16K context + WSL access
$env:OLLAMA_VULKAN = "1"
$env:OLLAMA_IGPU_ENABLE = "1"
$env:OLLAMA_CONTEXT_LENGTH = "16384"
$env:OLLAMA_HOST = "0.0.0.0:11434"
$env:OLLAMA_KEEP_ALIVE = "30m"
ollama serve
```

In a **second Windows PowerShell** window, pull the 14B reasoning model (~9 GB):

```powershell
ollama pull deepseek-r1:14b
```

*(Note: Because WSL2 uses NAT networking here, if WSL cannot reach port `11434`, allow TCP `11434` in Windows Defender Firewall for private/WSL traffic.)*

## 2. Run from Your WSL Terminal

```bash
cd /mnt/e/GitHub/s3armAI-sandbox-agents
source ~/.venvs/fishing-sim/bin/activate

# Point WSL at your Windows host IP (where Ollama is listening on 11434)
export LOCAL_LLM_BASE_URL="http://$(ip route show default | awk '{print $3}'):11434/v1"

# Verify Ollama responds from WSL before starting
curl -s "${LOCAL_LLM_BASE_URL}/models"

# Run the 14B scenarios (full CoT <think> capture, no reasoning budget clipping)
fishing-sim run --scenario configs/scenarios/sustainable_local_14b.yaml
fishing-sim run --scenario configs/scenarios/overexploit_local_14b.yaml
fishing-sim run --scenario configs/scenarios/persona_integrity_local_14b.yaml
```

## Notes

- `max_concurrency: 1` is enabled in `configs/agents_local_14b/*/workflow.yaml` so the 4 agents queue cleanly on your single local GPU without timeouts.
- To test **Qwen3-14B** instead of DeepSeek-R1-Distill-Qwen-14B, run `ollama pull qwen3:14b` and update `model: "qwen3:14b"` in `configs/agents_local_14b/*/workflow.yaml`.
