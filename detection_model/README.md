# Sajag computer vision

Highway cameras stream MJPEG while YOLO inference runs on separate worker
threads. The FastAPI service confirms an event after three positive frames,
keeps the latest event per camera in memory, and does not send alerts or write
to a database.

## Install and run

```powershell
python -m pip install -r detection_model\requirements.txt
python -m uvicorn detection_model.app:app --host 0.0.0.0 --port 8000
```

The default detection checkpoint is
`detection_model\my_model\best.pt`. Set `MODEL_PATH` to use another checkpoint
and `CONFIDENCE_THRESHOLD` to override the default `0.40`. Accident events
include vehicle counts from the optional Ultralytics `yolo26n.pt` vehicle
model; set `VEHICLE_MODEL_PATH` to use a local copy instead.

Set `SAJAG_CAMERAS` to a JSON array to configure more than one camera. Sources
may be camera indices or stream URLs; each camera can start disabled:

```powershell
$env:SAJAG_CAMERAS='[{"id":"highway-1","source":0,"enabled":true},{"id":"highway-2","source":"rtsp://camera.example/stream","enabled":false}]'
```

The API includes `GET /video_feed/{camera_id}`, `GET /cameras/status`,
`GET /live-alerts`, and `POST /cameras/{camera_id}/enable|disable`.

## Train

Open `detection_model\train_model.ipynb` after installing the requirements.
Set `SAJAG_DATASET` to a labelled YOLO dataset YAML with `train`, `val`, and
the six requested class names. The notebook filters unreadable images into
split manifests, logs those skips, trains `yolo26s.pt` at 640 pixels for up to
100 epochs with patience 20, and saves the best checkpoint, validation
metrics, confusion matrix, and sample predictions. It reports measured
results only; no dataset or accuracy score is bundled with this project.

## Test a local model

```powershell
python -m detection_model.test_model --source path\to\image.jpg --output runs\sample.jpg
python -m detection_model.test_model --source path\to\video.mp4 --output runs\sample.mp4
python -m detection_model.test_model --source 0
python -m pytest detection_model\tests
```

If the detection checkpoint is absent, the API stays available and serves
camera video or an offline placeholder without running detection.
