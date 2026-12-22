# Cross-platform speech inference

The system separates interactive dictation from model execution. The macOS application owns the microphone, hotkey, application awareness and text insertion. A Windows service owns the speech model and exposes a small HTTP contract. This lets two distinct operating systems share a single inference backend without moving CUDA dependencies to the client.

```mermaid
sequenceDiagram
  participant U as User
  participant M as macOS client
  participant W as Windows FastAPI
  participant C as CTranslate2 / faster-whisper
  U->>M: Press and hold hotkey
  M->>M: Capture WAV
  U->>M: Release hotkey
  M->>W: GET / (readiness and device)
  M->>W: POST /transcribe (multipart WAV)
  W->>W: Validate content & create temporary file
  W->>C: Lazy load / reuse model, decode with vocabulary prompt
  C-->>W: Segments and language confidence
  W->>W: Assemble segments, optional spoken punctuation, cleanup
  W-->>M: text, language, language_probability
  M->>U: Paste or copy text
  Note over M,W: On connection failure, preserve pending audio for retry
```

## Runtime and failure handling

| Component | Source | Design decision |
| --- | --- | --- |
| HTTP inference | `whisper_server.py` | Lazy model initialization, model reuse, health and client visibility, temporary input cleanup |
| Device and decoding policy | `whisper_quality.py`, `whisper_nvidia_path.py` | CTranslate2 compute type, audio-duration-aware beam settings, CUDA library discovery |
| Remote client | `whisper-client-mac.py` | macOS microphone/hotkey, HTTP health probe, response timeout, local pending recording recovery |
| Transcript processing | `whisper_text_post.py`, `whisper_vocab.py` | Spoken punctuation and user vocabulary as separate stages |
| Windows local client | `whisper_hotkey_core.py`, `whisper-hotkey.py` | Local push-to-talk and transport-independent text insertion |
| Distribution | `packaging/`, `WhisperServer.spec` | Native client packaging and Windows server distribution |

The server reports the active device via `GET /`, with `ready=false` until weights have loaded. Its existing CUDA error policy can switch to CPU on specific initialization or runtime failures. That improves continuity but changes latency and resource usage. Check the returned device when assessing GPU inference, and do not infer GPU execution merely from a requested CUDA configuration.

The HTTP API accepts audio uploads and exposes operational information without authentication. Deploy within a trusted private network, restrict firewall access to client machines, and use an authenticated TLS gateway if remote access needs a wider trust boundary. Keep production credentials and personal recordings outside Git. This is a desktop inference service, not a hardened public multi-tenant API.

## Verification

`tests/test_http_contract.py` uses the real FastAPI routes and a deterministic injected model. It checks multipart parsing, language and initial prompt forwarding, text/metadata response shape, type rejection, and temporary-file cleanup. It does not claim model quality, GPU performance, macOS hardware behavior or remote network latency. For those, run a real recording through two machines and check both the transcript and actual backend device.
