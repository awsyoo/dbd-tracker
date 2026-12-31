"""Compare the same ONNX inference on available providers; does not change tracker settings."""
import argparse
import json
from pathlib import Path
import time

import numpy as np
from dbd_tracker.recognition.metrics import latency_summary


def benchmark(model,feeds,iterations=20,warmup=3):
    import onnxruntime as ort
    if not 1<=iterations<=1000 or not 1<=warmup<=30:raise ValueError("Invalid benchmark iteration count")
    providers=ort.get_available_providers()
    report={"runtime":ort.__version__,"available_providers":providers,"iterations":iterations,"providers":{}}
    baseline=None
    for provider in ("CPUExecutionProvider","CUDAExecutionProvider"):
        if provider not in providers:continue
        options=ort.SessionOptions()
        options.intra_op_num_threads=2;options.inter_op_num_threads=2
        try:
            session=ort.InferenceSession(str(model),sess_options=options,providers=[provider])
            if session.get_providers()[0]!=provider:
                report["providers"][provider]={"error":"provider fallback"}
                continue
            for _ in range(warmup):session.run(None,feeds)
            durations=[]
            for _ in range(iterations):
                start=time.perf_counter();outputs=session.run(None,feeds);durations.append((time.perf_counter()-start)*1000)
            if baseline is None:baseline=outputs
            equivalent=len(outputs)==len(baseline) and all(a.shape==b.shape and np.allclose(a,b,rtol=1e-3,atol=1e-4) for a,b in zip(outputs,baseline))
            report["providers"][provider]={"latency_ms":latency_summary(durations),"outputs_match_cpu":bool(equivalent)}
        except Exception as exc:
            report["providers"][provider]={"error":type(exc).__name__}
    return report


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model",type=Path);parser.add_argument("input",type=Path,help="Local NPZ, keys equal model input names")
    parser.add_argument("--iterations",type=int,default=20)
    args=parser.parse_args()
    with np.load(args.input,allow_pickle=False) as archive:
        feeds={name:archive[name] for name in archive.files}
    print(json.dumps(benchmark(args.model,feeds,args.iterations),indent=2))


if __name__=="__main__":main()
