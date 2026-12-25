from __future__ import annotations

import argparse
from pathlib import Path

import cv2

from detection_model.config import confidence_threshold, model_path
from detection_model.detection import DetectionService, draw_detections


def run(source: str, output: Path, confidence: float) -> None:
    model_file = model_path()
    if not model_file.is_file():
        raise FileNotFoundError(
            f"Detection model not found at {model_file}. Train the model or set MODEL_PATH."
        )
    detector = DetectionService(configured_model_path=model_file, confidence=confidence)
    source_path = Path(source)
    if source.isdecimal() and not source_path.exists():
        _run_webcam(int(source), detector)
    elif source_path.is_file() and source_path.suffix.lower() in {
        ".jpg",
        ".jpeg",
        ".png",
        ".bmp",
        ".webp",
        ".tif",
        ".tiff",
    }:
        _run_image(source_path, output, detector)
    elif source_path.is_file():
        _run_video(source_path, output, detector)
    else:
        raise FileNotFoundError(f"Input image or video not found: {source_path}")


def _read_image(path: Path):
    frame = cv2.imread(str(path))
    if frame is None:
        raise ValueError(f"OpenCV could not read image: {path}")
    return frame


def _run_image(path: Path, output: Path, detector: DetectionService) -> None:
    frame = _read_image(path)
    snapshot = detector.detect(frame)
    output.parent.mkdir(parents=True, exist_ok=True)
    if not cv2.imwrite(str(output), draw_detections(frame, snapshot.detections)):
        raise OSError(f"Could not write annotated image to {output}")
    print(f"Detections: {len(snapshot.detections)}")
    print(f"Vehicle counts: {snapshot.vehicle_counts}")
    print(f"Saved: {output}")


def _run_video(path: Path, output: Path, detector: DetectionService) -> None:
    capture = cv2.VideoCapture(str(path))
    if not capture.isOpened():
        capture.release()
        raise OSError(f"Could not open video: {path}")
    fps = capture.get(cv2.CAP_PROP_FPS)
    width = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT))
    output.parent.mkdir(parents=True, exist_ok=True)
    writer = cv2.VideoWriter(
        str(output),
        cv2.VideoWriter_fourcc(*"mp4v"),
        fps if fps > 0 else 25.0,
        (width, height),
    )
    if not writer.isOpened():
        capture.release()
        raise OSError(f"Could not create output video: {output}")
    try:
        while True:
            success, frame = capture.read()
            if not success:
                break
            snapshot = detector.detect(frame)
            writer.write(draw_detections(frame, snapshot.detections))
    finally:
        capture.release()
        writer.release()
    print(f"Saved annotated video: {output}")


def _run_webcam(camera_index: int, detector: DetectionService) -> None:
    capture = cv2.VideoCapture(camera_index)
    if not capture.isOpened():
        capture.release()
        raise OSError(f"Could not open webcam: {camera_index}")
    try:
        while True:
            success, frame = capture.read()
            if not success:
                raise OSError(f"Webcam {camera_index} stopped returning frames.")
            snapshot = detector.detect(frame)
            cv2.imshow("Sajag detection — press q to exit", draw_detections(frame, snapshot.detections))
            if cv2.waitKey(1) & 0xFF == ord("q"):
                break
    finally:
        capture.release()
        cv2.destroyAllWindows()


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the Sajag YOLO model on an image, video, or webcam.")
    parser.add_argument("--source", required=True, help="Image/video path or webcam index (for example, 0).")
    parser.add_argument("--output", type=Path, default=Path("prediction.jpg"), help="Annotated image/video output path.")
    parser.add_argument("--confidence", type=float, default=confidence_threshold(), help="Detection confidence threshold.")
    arguments = parser.parse_args()
    run(arguments.source, arguments.output, arguments.confidence)


if __name__ == "__main__":
    main()
