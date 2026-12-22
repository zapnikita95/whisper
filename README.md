# Whisper — cross-platform speech inference

**Push-to-talk dictation on macOS, with a reusable Windows GPU inference service.**

A desktop speech system that decouples interactive voice capture from model execution. The Mac client handles recording, hotkeys and text insertion. A Windows server can run faster-whisper in a persistent CTranslate2 worker, allowing the client to use a remote CUDA device over a private network. Windows also has its own local dictation client.

[Architecture and API](docs/architecture.md) · [Russian setup guide](README.ru.md) · [Project website](https://zapnikita95.github.io/whisper)

```mermaid
flowchart LR
  subgraph Mac[macOS]
    H[Global hotkey] --> R[Microphone capture]
    R --> C[WAV and vocabulary prompt]
    O[Text insertion / clipboard]
    Q[Pending recording recovery]
  end
  subgraph Win[Windows inference host]
    A[FastAPI] --> W[faster-whisper / CTranslate2]
    W --> T[Transcript post-processing]
  end
  C -->|Multipart HTTP over private network| A
  T -->|Text and language confidence| O
  C -->|Transport failure| Q
```

## Architecture highlights

| Concern | Implementation |
| --- | --- |
| Cross-platform inference | macOS client uses health probing and multipart HTTP. Windows owns model weights and execution backend. |
| GPU lifecycle | Lazy initialization, shared model instance, CUDA dependency discovery, compute type selection, visible readiness and device. |
| Decoding | Duration-aware beam settings, independent prompt construction, language selection and configurable VAD. |
| Voice interaction | Push-to-talk hotkey, microphone capture, active application context, vocabulary and spoken punctuation. |
| Connectivity | Separate connect and response timeouts, local pending transcription recovery, client presence tracking. |
| Desktop delivery | Windows executable build recipes, macOS native packaging and client setup scripts. |

This architecture avoids duplicating the full model stack on the interactive client. It also exposes the network boundary and lets the server distinguish CUDA initialization problems from text-processing and transport errors. The current backend can fall back to CPU on specific CUDA failures; check the **actual device** reported by the health route before interpreting performance.

## Quick start

Use a private network or trusted VPN between the two machines. The existing HTTP server exposes unauthenticated inference and model controls, so restrict access to your intended clients. Do not publish port 8000 directly on the Internet.

### Windows inference host

Python 3.10+ and a compatible NVIDIA driver are required for CUDA execution. The dependency list includes Windows CUDA runtime support and desktop components.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe whisper-server.py --host 0.0.0.0 --port 8000 --model large-v3 --device cuda --compute-type int8_float16
```

The model is loaded on the first request. The health endpoint reports the requested/resolved model, active device and readiness. Weights may be downloaded from the selected model repository when not yet cached.

```powershell
Invoke-RestMethod http://127.0.0.1:8000/
```

Optional: run `--device cpu --compute-type int8` for a CPU-only host. It enables the same protocol with different performance characteristics.

### macOS dictation client

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r packaging/requirements-mac-client.txt
python whisper-client-mac.py --server http://WINDOWS_PRIVATE_IP:8000 --no-hotkey-prompt
```

Replace `WINDOWS_PRIVATE_IP` with the host's address on your private network. Grant microphone, accessibility and input-monitoring permissions as needed. Hold Control+Shift+Option to record, then release to transcribe. The hotkey can be changed through `--hotkey` or the client settings. Check the client settings if a stored server address overrides the CLI option.

### Test the API without the GUI

```bash
curl http://WINDOWS_PRIVATE_IP:8000/
curl -X POST 'http://WINDOWS_PRIVATE_IP:8000/transcribe?language=en&spoken_punctuation=false' \
  -H 'X-Whisper-Client: example-cli' \
  -F 'audio=@sample.wav;type=audio/wav' \
  -F 'initial_prompt=Technical vocabulary'
```

Supply your own WAV sample. The response schema is:

```json
{"text": "Example transcript.", "language": "en", "language_probability": 0.99}
```

The values above illustrate the schema and are not benchmark results. `GET /clients` and `GET /models` expose diagnostics and model presets; see the [architecture note](docs/architecture.md) for the execution sequence.

## Verification without a GPU

The HTTP contract suite tests the actual FastAPI routes using a deterministic model at the inference boundary. It verifies audio upload, metadata response, query/form parameter forwarding, malformed content rejection and temporary input cleanup. It does not measure recognition accuracy or GPU throughput.

```sh
python -m pip install -r requirements-contract.txt
python -m unittest discover -s tests -p test_http_contract.py -v
```

The shipped unit tests also cover text processing, decoding policy and application context. For a full integration check across two devices, use a real recording with the quick-start commands and inspect both the transcript and actual backend device.

## Repository map

| Path | Purpose |
| --- | --- |
| `whisper_server.py` | Real FastAPI runtime and model lifecycle |
| `whisper-client-mac.py` | Push-to-talk macOS client, remote transcription and recovery |
| `whisper_quality.py` | Model and decoding policy |
| `whisper_models.py`, `whisper_model_hub.py` | Model presets and downloads |
| `whisper_text_post.py`, `whisper_vocab.py` | Transcript normalization and vocabulary handling |
| `whisper_pending_queue.py` | Pending recording support for the Windows client |
| `packaging/` | Desktop distribution and native helpers |
| `tests/` | Deterministic contract and unit checks |

The public repository contains the cross-platform application and its source under the existing [license](LICENSE). The technical setup guide remains available in [Russian](README.ru.md).
