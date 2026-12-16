"""Optional local OCR process. Input is an in-memory PNG with no EXIF data."""

import json
import sys
from contextlib import redirect_stdout


def offline(event, _args):
    if event in ("socket.connect", "socket.getaddrinfo", "socket.sendto"):
        raise PermissionError("OCR must use the packaged local models")


def main():
    sys.addaudithook(offline)
    with redirect_stdout(sys.stderr):
        from rapidocr import RapidOCR

        engine = RapidOCR(
            params={
                "Global.log_level": "error",
                "Global.text_score": 0.05,
                "EngineConfig.onnxruntime.intra_op_num_threads": 4,
                "EngineConfig.onnxruntime.inter_op_num_threads": 1,
            }
        )
        # Keep low-confidence boxes for review instead of silently removing a cell.
        output = engine(sys.stdin.buffer.read(), use_cls=False)
        boxes = (
            []
            if output.boxes is None
            else [
                [text, float(score), box.tolist()]
                for text, score, box in zip(output.txts, output.scores, output.boxes, strict=True)
            ]
        )
    json.dump(boxes, sys.stdout, ensure_ascii=False, allow_nan=False)


if __name__ == "__main__":
    main()
