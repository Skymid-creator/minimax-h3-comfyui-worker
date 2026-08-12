"""Media-aware wrapper around RunPod's ComfyUI serverless worker.

The upstream worker only uploads PNG inputs and only understands image outputs.
This wrapper adds URL/base64 input files and discovers generated video/audio
files while preserving the upstream queueing, monitoring, and error handling.
"""

import base64
import copy
import ipaddress
import json
import os
import shutil
import socket
import uuid
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests
import runpod

import base_handler


INPUT_DIR = Path("/comfyui/input")
OUTPUT_DIR = Path("/comfyui/output")
VOLUME_OUTPUT_DIR = Path("/runpod-volume/outputs")
DEFAULT_WORKFLOW = Path("/workflows/minimax_h3_novita_api.json")

ALLOWED_INPUT_NAMES = {
    "reference_image_1.png",
    "reference_image_2.png",
    "reference_image_3.png",
    "reference_video.mp4",
    "reference_audio.wav",
}
OUTPUT_EXTENSIONS = {
    ".mp4",
    ".webm",
    ".mkv",
    ".mov",
    ".gif",
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
    ".wav",
    ".mp3",
    ".flac",
}


def _safe_public_url(url):
    parsed = urlparse(url)
    if parsed.scheme != "https" or not parsed.hostname:
        raise ValueError("Input URLs must use HTTPS")
    for info in socket.getaddrinfo(parsed.hostname, parsed.port or 443):
        address = ipaddress.ip_address(info[4][0])
        if not address.is_global:
            raise ValueError("Input URL resolves to a private or reserved address")
    return url


def _download(url, destination):
    max_bytes = int(os.environ.get("MAX_INPUT_FILE_MB", "300")) * 1024 * 1024
    current = _safe_public_url(url)
    for _ in range(5):
        with requests.get(current, stream=True, timeout=(15, 300), allow_redirects=False) as response:
            if response.is_redirect or response.is_permanent_redirect:
                current = _safe_public_url(urljoin(current, response.headers["location"]))
                continue
            response.raise_for_status()
            written = 0
            with destination.open("wb") as output:
                for chunk in response.iter_content(1024 * 1024):
                    if not chunk:
                        continue
                    written += len(chunk)
                    if written > max_bytes:
                        raise ValueError(f"Input file exceeds {max_bytes // (1024 * 1024)} MB")
                    output.write(chunk)
            return
    raise ValueError("Too many redirects while downloading an input file")


def _write_input_files(files):
    INPUT_DIR.mkdir(parents=True, exist_ok=True)
    for item in files or []:
        name = item.get("name", "")
        if name not in ALLOWED_INPUT_NAMES:
            raise ValueError(f"Unsupported input filename: {name}")
        destination = INPUT_DIR / name
        if "url" in item:
            _download(item["url"], destination)
        elif "data" in item:
            encoded = item["data"].split(",", 1)[-1]
            blob = base64.b64decode(encoded, validate=True)
            max_bytes = int(os.environ.get("MAX_INPUT_FILE_MB", "300")) * 1024 * 1024
            if len(blob) > max_bytes:
                raise ValueError(f"Input file exceeds {max_bytes // (1024 * 1024)} MB")
            destination.write_bytes(blob)
        else:
            raise ValueError(f"{name} needs either a url or base64 data value")


def _load_workflow(job_input):
    workflow = copy.deepcopy(job_input.get("workflow"))
    if workflow is None:
        workflow = json.loads(DEFAULT_WORKFLOW.read_text())

    if "prompt" in job_input:
        workflow["136"]["inputs"]["prompt"] = str(job_input["prompt"])
    if "duration" in job_input:
        duration = float(job_input["duration"])
        if not 1 <= duration <= 15:
            raise ValueError("duration must be between 1 and 15 seconds")
        workflow["132"]["inputs"]["value"] = duration
    if "seed" in job_input:
        workflow["129"]["inputs"]["noise_seed"] = int(job_input["seed"])
    return workflow


def _snapshot_outputs():
    if not OUTPUT_DIR.exists():
        return {}
    return {
        str(path): (path.stat().st_mtime_ns, path.stat().st_size)
        for path in OUTPUT_DIR.rglob("*")
        if path.is_file()
    }


def _collect_outputs(before, job_id):
    inline_limit = int(os.environ.get("MAX_INLINE_OUTPUT_MB", "3")) * 1024 * 1024
    collected = []
    if not OUTPUT_DIR.exists():
        return collected

    for path in sorted(OUTPUT_DIR.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in OUTPUT_EXTENSIONS:
            continue
        state = (path.stat().st_mtime_ns, path.stat().st_size)
        if before.get(str(path)) == state:
            continue

        relative_name = str(path.relative_to(OUTPUT_DIR))
        size = path.stat().st_size
        if os.environ.get("BUCKET_ENDPOINT_URL"):
            url = base_handler.rp_upload.upload_image(job_id, str(path))
            collected.append({"filename": relative_name, "type": "s3_url", "data": url})
        elif size <= inline_limit:
            data = base64.b64encode(path.read_bytes()).decode("ascii")
            collected.append({"filename": relative_name, "type": "base64", "data": data})
        elif Path("/runpod-volume").is_dir():
            destination = VOLUME_OUTPUT_DIR / job_id / relative_name
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, destination)
            collected.append(
                {"filename": relative_name, "type": "network_volume", "path": str(destination)}
            )
        else:
            collected.append(
                {
                    "filename": relative_name,
                    "type": "too_large",
                    "error": "Configure S3-compatible object storage for this output",
                }
            )
    return collected


def handler(job):
    job_copy = copy.deepcopy(job)
    job_input = job_copy.setdefault("input", {})
    before = _snapshot_outputs()
    try:
        _write_input_files(job_input.pop("files", None))
        job_input["workflow"] = _load_workflow(job_input)
        result = base_handler.handler(job_copy)
        files = _collect_outputs(before, str(job.get("id") or uuid.uuid4()))
        if files:
            response = {"files": files}
            if isinstance(result, dict) and result.get("details"):
                response["warnings"] = result["details"]
            return response
        return result
    except Exception as exc:
        return {"error": str(exc)}


if __name__ == "__main__":
    runpod.serverless.start({"handler": handler})
