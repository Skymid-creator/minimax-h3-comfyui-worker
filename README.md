# MiniMax H3 ComfyUI worker for Novita

This image extends RunPod's ComfyUI serverless worker with:

- ComfyUI `v0.32.0` pinned exactly.
- Built-in Comfy Kitchen attention selected per workflow, with ComfyUI's safe PyTorch fallback when unavailable.
- MiniMax H3 API workflow for three images, one video, and one audio file.
- HTTPS/base64 media inputs.
- Video/audio output discovery.
- Models loaded from a Novita Network Volume mounted at `/runpod-volume`.

No model weights are included in the container image.

## Network-volume layout

```text
/runpod-volume/models/diffusion_models/minimax_h3_ref2va_pruned_int8_convrot.safetensors
/runpod-volume/models/text_encoders/qwen3vl_32b_minimax_h3_int8_convrot.safetensors
/runpod-volume/models/vae/minimax_h3_video_vae_fp16.safetensors
/runpod-volume/models/vae/minimax_h3_audio_vae_fp32.safetensors
```

## Request input

The five input files should normally be supplied as temporary HTTPS object-storage URLs so the Novita request stays small.

```json
{
  "input": {
    "prompt": "Describe the desired shot",
    "duration": 1,
    "seed": 42,
    "files": [
      {"name": "reference_image_1.png", "url": "https://example.com/image1.png"},
      {"name": "reference_image_2.png", "url": "https://example.com/image2.png"},
      {"name": "reference_image_3.png", "url": "https://example.com/image3.png"},
      {"name": "reference_video.mp4", "url": "https://example.com/video.mp4"},
      {"name": "reference_audio.wav", "url": "https://example.com/audio.wav"}
    ]
  }
}
```

For outputs above 3 MB, configure S3-compatible storage or retrieve the saved file from `/runpod-volume/outputs/<job-id>/`.

## Novita endpoint settings

- Type: Async
- Workers: minimum `0`, maximum `1`
- Idle timeout: `45` seconds
- Max concurrency: `1`
- Network Volume mount: `/runpod-volume`
- Image: `ghcr.io/<owner>/minimax-h3-comfyui-worker:v0.32.0`
