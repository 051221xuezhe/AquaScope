"""显卡自检：判断这台机器是否适合显卡演示。

setup.ps1（环境复现）与 start.ps1（启动前预检）共用本脚本。只用标准库，
torch 缺失时也能给出结论：先看 nvidia-smi，再看 torch.cuda。

用法：
    .venv\\Scripts\\python.exe scripts\\gpu-check.py
    .venv\\Scripts\\python.exe scripts\\gpu-check.py --json --out .runtime\\gpu.json
    .venv\\Scripts\\python.exe scripts\\gpu-check.py --require-gpu   # 无 GPU 时退出码 2
"""

from __future__ import annotations

import argparse
import json
import platform
import shutil
import subprocess
import sys
from importlib import util as importlib_util
from pathlib import Path
from typing import Any


def nvidia_smi() -> dict[str, Any]:
    executable = shutil.which("nvidia-smi")
    if executable is None:
        return {"available": False, "reason": "PATH 中找不到 nvidia-smi", "gpus": []}
    try:
        completed = subprocess.run(
            [executable, "--query-gpu=name,memory.total,driver_version", "--format=csv,noheader"],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"available": False, "reason": f"nvidia-smi 调用失败：{exc}", "gpus": []}
    if completed.returncode != 0:
        return {
            "available": False,
            "reason": (completed.stderr or "nvidia-smi 返回非零退出码").strip(),
            "gpus": [],
        }
    gpus = []
    for line in completed.stdout.splitlines():
        parts = [part.strip() for part in line.split(",")]
        if len(parts) >= 3:
            gpus.append({"name": parts[0], "memory": parts[1], "driver": parts[2]})
    return {"available": bool(gpus), "gpus": gpus, "reason": "" if gpus else "未枚举到显卡"}


def torch_info() -> dict[str, Any]:
    if importlib_util.find_spec("torch") is None:
        return {"installed": False}
    try:
        import torch  # type: ignore[import-not-found]
    except Exception as exc:  # pragma: no cover - 损坏的 torch 安装
        return {"installed": True, "error": str(exc), "cuda_available": False}
    info: dict[str, Any] = {
        "installed": True,
        "version": getattr(torch, "__version__", "unknown"),
        "cuda_available": bool(torch.cuda.is_available()),
        "cuda_version": getattr(getattr(torch, "version", None), "cuda", None),
        "device_name": None,
        "capability": None,
        "total_memory_gb": None,
    }
    if info["cuda_available"]:
        props = torch.cuda.get_device_properties(0)
        info.update(
            device_name=props.name,
            capability=f"{props.major}.{props.minor}",
            total_memory_gb=round(props.total_memory / (1024**3), 1),
        )
    return info


def collect() -> dict[str, Any]:
    nvidia = nvidia_smi()
    torch = torch_info()
    inference_gpu = bool(torch.get("cuda_available"))
    notes: list[str] = []
    if not nvidia.get("available"):
        notes.append("未检测到 NVIDIA 显卡：普通测试环境可用，显卡演示请换机器或检查驱动。")
    if not torch.get("installed"):
        notes.append("未安装 torch：只能用占位/测试环境；显卡演示需先安装 requirements.txt 或 requirements-cu126.txt。")
    elif not inference_gpu:
        notes.append("torch 已安装但 CUDA 不可用：将使用 CPU 推理，速度明显变慢。")
    if torch.get("installed") and inference_gpu and not nvidia.get("available"):
        notes.append("torch 报告 CUDA 可用，但 nvidia-smi 不可用，请核对驱动与 PATH。")
    return {
        "platform": {
            "system": platform.system(),
            "release": platform.release(),
            "machine": platform.machine(),
            "python": platform.python_version(),
            "executable": sys.executable,
        },
        "nvidia_smi": nvidia,
        "torch": torch,
        "gpu_ready": bool(nvidia.get("available")) or inference_gpu,
        "inference_gpu_ready": inference_gpu,
        "notes": notes,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="AquaScope 显卡自检")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    parser.add_argument("--require-gpu", action="store_true", help="没有可用 GPU 时返回退出码 2")
    parser.add_argument("--out", default=None, help="把 JSON 写入文件")
    args = parser.parse_args(argv)

    report = collect()
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print("== AquaScope 显卡自检 ==")
        print(f"平台：{report['platform']['system']} {report['platform']['release']} / Python {report['platform']['python']}")
        gpus = report["nvidia_smi"]["gpus"]
        if gpus:
            for gpu in gpus:
                print(f"显卡：{gpu['name']}｜显存 {gpu['memory']}｜驱动 {gpu['driver']}")
        else:
            print(f"显卡：未检测到（{report['nvidia_smi'].get('reason')}）")
        torch = report["torch"]
        if torch.get("installed"):
            print(f"torch：{torch.get('version')}，CUDA 可用：{torch.get('cuda_available')}"
                  f"{('，设备：' + torch['device_name']) if torch.get('device_name') else ''}")
        else:
            print("torch：未安装")
        print(f"结论：GPU 硬件 {'可用' if report['gpu_ready'] else '不可用'}｜"
              f"GPU 推理 {'可用' if report['inference_gpu_ready'] else '不可用'}")
        for note in report["notes"]:
            print(f"提示：{note}")

    if args.require_gpu and not report["inference_gpu_ready"]:
        print("错误：本模式要求 CUDA 可用的 torch，自检未通过。", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
