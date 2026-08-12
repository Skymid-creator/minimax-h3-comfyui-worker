FROM runpod/worker-comfyui:5.8.6-base

ARG COMFYUI_VERSION=v0.32.0

USER root

# Replace the worker's older ComfyUI checkout with the exact stable release that
# includes the MiniMax H3 VAE and peak-memory fixes.
RUN rm -rf /comfyui \
    && git clone --depth 1 --branch "${COMFYUI_VERSION}" \
       https://github.com/Comfy-Org/ComfyUI.git /comfyui \
    && uv pip install -r /comfyui/requirements.txt \
    && uv pip install "transformers>=4.50.3,<5" "huggingface-hub<1.0" \
    && cd /comfyui \
    && timeout 300 python main.py --quick-test-for-ci --cpu

COPY extra_model_paths.yaml /comfyui/extra_model_paths.yaml
COPY workflow.json /workflows/minimax_h3_novita_api.json

# Keep the upstream worker intact and wrap it with media-file input/output
# support needed by this image + video + audio workflow.
RUN mv /handler.py /base_handler.py
COPY handler.py /handler.py

ENV COMFYUI_VERSION=v0.32.0 \
    NETWORK_VOLUME_DEBUG=true \
    MAX_INPUT_FILE_MB=300 \
    MAX_INLINE_OUTPUT_MB=3

WORKDIR /
CMD ["/start.sh"]
